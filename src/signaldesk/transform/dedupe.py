from datetime import UTC, datetime

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from signaldesk.db.models import Account, AccountAlias
from signaldesk.transform.normalize import account_key, normalize_domain, normalize_name

# High on purpose: a wrong merge is worse than a duplicate.
FUZZY_THRESHOLD = 92
# Short names ("ema", "tide") only ever match exactly.
MIN_FUZZY_LEN = 5


def domains_conflict(a: str | None, b: str | None) -> bool:
    """True only when both sides have a domain and the domains differ."""
    return bool(a and b and a != b)


def pick_match(
    name_norm: str,
    candidates: list[tuple[int, str]],
    threshold: int = FUZZY_THRESHOLD,
) -> int | None:
    """Return the id of the best fuzzy match at or above the threshold, else None."""
    if len(name_norm) < MIN_FUZZY_LEN:
        return None
    best_id, best_score = None, 0.0
    for account_id, candidate in candidates:
        if len(candidate) < MIN_FUZZY_LEN:
            continue
        score = fuzz.token_sort_ratio(name_norm, candidate)
        if score >= threshold and score > best_score:
            best_id, best_score = account_id, score
    return best_id


def _find(session: Session, name_norm: str, dom: str | None, key: str) -> Account | None:
    # 1. Stable id
    account = session.scalar(select(Account).where(Account.signaldesk_id == key))
    if account:
        return account

    # 2. Same registrable domain
    if dom:
        account = session.scalar(
            select(Account).where(Account.domain == dom).order_by(Account.id)
        )
        if account:
            return account

    # 3. Exact normalized name, then exact alias (unless the domains disagree)
    same_name = session.scalars(
        select(Account).where(Account.name_norm == name_norm).order_by(Account.id)
    )
    for account in same_name:
        if not domains_conflict(account.domain, dom):
            return account
    same_alias = session.scalars(
        select(Account)
        .join(AccountAlias, AccountAlias.account_id == Account.id)
        .where(AccountAlias.alias == name_norm)
        .order_by(Account.id)
    )
    for account in same_alias:
        if not domains_conflict(account.domain, dom):
            return account

    # 4. Fuzzy match, only among names that start with the same word
    first = name_norm.split()[0]
    candidates: list[tuple[int, str]] = []
    names = session.execute(
        select(Account.id, Account.name_norm, Account.domain)
        .where(Account.name_norm.like(f"{first}%"))
        .order_by(Account.id)
    )
    candidates += [(i, n) for i, n, d in names if not domains_conflict(d, dom)]
    aliases = session.execute(
        select(AccountAlias.account_id, AccountAlias.alias, Account.domain)
        .join(Account, Account.id == AccountAlias.account_id)
        .where(AccountAlias.alias.like(f"{first}%"))
        .order_by(AccountAlias.account_id)
    )
    candidates += [(i, a) for i, a, d in aliases if not domains_conflict(d, dom)]
    match_id = pick_match(name_norm, candidates)
    return session.get(Account, match_id) if match_id else None


def _add_alias(session: Session, account: Account, alias: str, source: str) -> None:
    exists = session.scalar(
        select(AccountAlias.id).where(
            AccountAlias.account_id == account.id, AccountAlias.alias == alias
        )
    )
    if exists is None:
        session.add(AccountAlias(account_id=account.id, alias=alias, source=source))
        session.flush()


def resolve_account(
    session: Session,
    name: str,
    domain: str | None = None,
    source: str = "unknown",
    country: str | None = None,
) -> tuple[Account, bool]:
    """Find or create the account for this company. Returns (account, created)."""
    name_norm = normalize_name(name)
    if not name_norm:
        raise ValueError(f"empty company name: {name!r}")
    dom = normalize_domain(domain)
    key = account_key(name, dom)
    now = datetime.now(UTC)

    account = _find(session, name_norm, dom, key)
    if account is None:
        account = Account(
            signaldesk_id=key,
            name=name.strip(),
            name_norm=name_norm,
            domain=dom,
            country=country,
            first_seen=now,
            last_seen=now,
        )
        session.add(account)
        session.flush()
        return account, True

    account.last_seen = now
    if dom and not account.domain:
        account.domain = dom
    if country and not account.country:
        account.country = country
    if name_norm != account.name_norm:
        _add_alias(session, account, name_norm, source)
    session.flush()
    return account, False