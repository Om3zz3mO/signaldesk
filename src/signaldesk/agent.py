import hashlib
import logging
import os
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from signaldesk.crm.base import CRMClient
from signaldesk.crm.sync import latest_scores
from signaldesk.db.models import Account, OutreachEvent, Score, Signal
from signaldesk.llm import LLMClient, LLMError
from signaldesk.transform.score import top_reasons

log = logging.getLogger(__name__)

PROMPT_VERSION = "v3.1"
NARRATIVE_WORDS = 90
EMAIL_WORDS = 140
MAX_SIGNALS = 6

DEFAULT_OFFER = (
    "We provide software that helps companies prepare for and keep up ISO 27001, TISAX, "
    "SOC 2 and NIS2 audits."
)

NARRATIVE_SYSTEM = (
    "You help a sales rep decide whether to call a company about security-compliance software. "
    "Write a short note on why this company may be worth a call. State ONLY what the facts say, "
    "close to their wording: which standard or role appears in which job post, and when. Do not "
    "interpret what the postings say about the company's plans, priorities, focus or investment. "
    "Do not invent numbers, names, events, products or opinions. If a fact is missing, say "
    f"nothing about it. Maximum {NARRATIVE_WORDS} words. Plain text only: no markdown, no "
    "headings, no bullets."
)
EMAIL_SYSTEM = (
    "You draft a first-touch email from a sales rep to the person responsible for security or "
    "compliance at a company. Use ONLY the facts provided for anything about the company. The "
    "reason for writing is the public job post(s) in the facts; do not claim to know anything "
    "else about the company or its compliance status, and do not interpret what the posts say "
    "about its plans or priorities. Describe what we do using ONLY the offer line provided; add "
    "no benefits, numbers or promises. No flattery, no pressure. End with one low-pressure "
    "question. Use the placeholders [Name], [Your name] and [Your company]. Format: first line "
    f"'Subject: ...', a blank line, then the body. Maximum {EMAIL_WORDS} words in total, "
    "plain text."
)

def offer_text() -> str:
    """What the sender's company does. Edit DEFAULT_OFFER, or set AGENT_OFFER, to match."""
    return os.environ.get("AGENT_OFFER", "").strip() or DEFAULT_OFFER

STANDARDS = {
    "ISO 27001": r"27001",
    "ISO 27701": r"27701",
    "ISO 42001": r"42001",
    "ISO 9001": r"\b9001\b",
    "TISAX": r"\btisax\b",
    "SOC 2": r"\bsoc[\s\-]?2\b",
    "SOC 1": r"\bsoc[\s\-]?1\b",
    "NIS2": r"\bnis[\s\-]?2\b",
    "DORA": r"\bdora\b",
    "GDPR": r"\bgdpr\b",
    "HIPAA": r"\bhipaa\b",
    "PCI DSS": r"\bpci\b",
    "NIST": r"\bnist\b",
    "ISAE 3402": r"\bisae\b",
    "ISMS": r"\bisms\b",
}
_STANDARD_RES = {name: re.compile(p, re.IGNORECASE) for name, p in STANDARDS.items()}
AVOID = re.compile(
    r"\b(breach\w*|hack\w*|fined|fines|lawsuit\w*|non-?complian\w*|revenue|funding|funded"
    r"|raised|acquisition|acquired|layoffs?"
    r"|signal\w*|invest\w*|commit\w*|focus\w*|priorit\w+|indicat\w+|suggest\w*|demonstrat\w+)\b",
    re.IGNORECASE,
)
NUMBER = re.compile(r"\d[\d,]*\d|\d")


class AgentError(Exception):
    pass


@dataclass(frozen=True)
class SignalFact:
    type: str
    evidence_text: str
    evidence_url: str
    detected_on: str


@dataclass(frozen=True)
class AccountFacts:
    account_id: int
    name: str
    domain: str | None
    country: str | None
    employee_count: int | None
    score: int
    reasons: str
    signals: tuple[SignalFact, ...]


def tidy_snippet(text: str, min_len: int = 100) -> str:
    """Evidence snippets are cut from longer text at fixed offsets, so long ones start and end
    mid-word. Drop the partial first and last words and mark the cut with an ellipsis."""
    text = " ".join((text or "").split())
    if len(text) < min_len:
        return text
    parts = text.split(" ")
    if len(parts) > 2:
        parts = parts[1:-1]
    return "..." + " ".join(parts) + "..."

def gather_facts(session: Session, account_id: int) -> AccountFacts | None:
    account = session.get(Account, account_id)
    score = session.scalar(
        select(Score).where(Score.account_id == account_id).order_by(Score.id.desc()).limit(1)
    )
    if account is None or score is None:
        return None
    rows = session.scalars(
        select(Signal)
        .where(Signal.account_id == account_id)
        .order_by(Signal.detected_at.desc(), Signal.id.desc())
    )
    newest_per_type: dict[str, Signal] = {}
    for row in rows:
        newest_per_type.setdefault(row.type, row)
    signals = tuple(
        SignalFact(
            type=row.type,
            evidence_text=tidy_snippet(row.evidence_text or ""),
            evidence_url=row.evidence_url or "",
            detected_on=row.detected_at.date().isoformat(),
        )
        for row in list(newest_per_type.values())[:MAX_SIGNALS]
    )
    return AccountFacts(
        account_id=account.id,
        name=account.name,
        domain=account.domain,
        country=account.country,
        employee_count=account.employee_count,
        score=score.score,
        reasons=top_reasons(score.reasons, n=5),
        signals=signals,
    )


def facts_text(f: AccountFacts) -> str:
    employees = f.employee_count if f.employee_count is not None else "unknown"
    lines = [
        f"Company: {f.name}",
        f"Website: {f.domain or 'unknown'}",
        f"Country: {f.country or 'unknown'}",
        f"Employees: {employees}",
        f"Score: {f.score}/100 ({f.reasons or 'no reasons recorded'})",
        "Evidence from public job posts:",
    ]
    for s in f.signals:
        url = f" ({s.evidence_url})" if s.evidence_url else ""
        lines.append(f'- [{s.detected_on}] {s.type}: "{s.evidence_text}"{url}')
    if not f.signals:
        lines.append("- none recorded")
    return "\n".join(lines)


def facts_hash(f: AccountFacts) -> str:
    raw = f"{facts_text(f)}|{PROMPT_VERSION}|{offer_text()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def user_prompt(f: AccountFacts, offer: str | None = None) -> str:
    text = f"Facts:\n{facts_text(f)}\n\n"
    if offer:
        text += f"Our offer (the only thing you may say about what we do): {offer}\n\n"
    return text + "Write it now."


def standards_in(text: str) -> set[str]:
    return {name for name, pattern in _STANDARD_RES.items() if pattern.search(text)}


def check_text(
    text: str, facts: AccountFacts, max_words: int, extra_source: str = ""
) -> list[str]:
    """Mechanical grounding check: standards, numbers and risky claims must come from the facts
    (plus whatever the caller passes as extra_source: the offer line for v2 emails, the grouped
    facts text for v3)."""
    problems: list[str] = []
    source = facts_text(facts) + "\n" + extra_source
    words = len(text.split())
    if words > max_words:
        problems.append(f"too long: {words} words, the limit is {max_words}")
    for name in sorted(standards_in(text) - standards_in(source)):
        problems.append(f"mentions {name}, which is not in the facts")
    flat = source.replace(",", "")
    for number in sorted({n.replace(",", "") for n in NUMBER.findall(text)}):
        if len(number) >= 2 and not re.search(rf"(?<!\d){re.escape(number)}(?!\d)", flat):
            problems.append(f"the number {number} is not in the facts")
    lowered = source.lower()
    for word in sorted({m.group(0).lower() for m in AVOID.finditer(text)}):
        if word not in lowered:
            problems.append(f"claims something about '{word}' that is not in the facts")
    return problems


def _problems(
    text: str, facts: AccountFacts, max_words: int, require_subject: bool, extra_source: str = ""
):
    problems = check_text(text, facts, max_words, extra_source)
    if require_subject and not text.lower().startswith("subject:"):
        problems.append("the email must start with 'Subject:'")
    return problems


def generate_checked(
    llm: LLMClient,
    system: str,
    facts: AccountFacts,
    max_words: int,
    require_subject: bool = False,
    max_tokens: int = 400,
    offer: str | None = None,
) -> tuple[str, list[str]]:
    """One answer, checked; if it fails, one retry that lists the problems."""
    user = user_prompt(facts, offer)
    extra = offer or ""
    text = llm.complete(system, user, max_tokens=max_tokens)
    problems = _problems(text, facts, max_words, require_subject, extra)
    if problems:
        listed = "\n".join(f"- {p}" for p in problems)
        retry = (
            f"{user}\n\nYour previous answer had these problems:\n{listed}\n"
            "Write it again, fixing every problem and using only the facts above."
        )
        text = llm.complete(system, retry, max_tokens=max_tokens)
        problems = _problems(text, facts, max_words, require_subject, extra)
    return text, problems


@dataclass
class BriefResult:
    event_id: int
    created: bool
    status: str
    narrative: str
    email: str
    problems: list[str] = field(default_factory=list)


def _brief_key(account_id: int, digest: str) -> str:
    return hashlib.sha256(f"brief|{account_id}|{digest}".encode()).hexdigest()


def _result(event: OutreachEvent, created: bool) -> BriefResult:
    p = event.payload
    return BriefResult(
        event.id, created, p["status"], p["narrative"], p["email"], list(p.get("problems", []))
    )


def build_brief(session: Session, llm: LLMClient, account_id: int) -> BriefResult:
    """Generate (or reuse) the brief and email draft for an account. Writes nothing to the CRM."""
    facts = gather_facts(session, account_id)
    if facts is None:
        raise AgentError(f"account {account_id} has no score yet")
    key = _brief_key(account_id, facts_hash(facts))
    existing = session.scalar(select(OutreachEvent).where(OutreachEvent.dedupe_key == key))
    if existing is not None:
        return _result(existing, created=False)

    from signaldesk import agent_v3  # imported here: agent_v3 imports this module

    if not facts.signals:
        raise AgentError(f"account {account_id} has no evidence to write about")
    narrative, note_problems = agent_v3.generate_note(llm, facts)
    email, email_problems = agent_v3.generate_email(llm, facts, offer=offer_text())
    problems = [f"note: {p}" for p in note_problems] + [f"email: {p}" for p in email_problems]
    event = OutreachEvent(
        account_id=account_id,
        type="brief",
        dedupe_key=key,
        payload={
            "status": "needs_review" if problems else "ready",
            "problems": problems,
            "narrative": narrative,
            "email": email,
            "facts": agent_v3.facts_text_v3(facts),
            "prompt_version": PROMPT_VERSION,
            "llm": llm.name,
        },
    )
    session.add(event)
    session.flush()
    event_id = event.id
    session.commit()
    return _result(session.get(OutreachEvent, event_id), created=True)


def ranked_accounts(session: Session, min_score: int = 60) -> list[tuple[int, int]]:
    ranked = [(a.id, s.score) for a, s in latest_scores(session) if s.score >= min_score]
    return sorted(ranked, key=lambda pair: (-pair[1], pair[0]))


@dataclass
class BatchSummary:
    created: int = 0
    cached: int = 0
    failed: int = 0


def generate_for_top(
    session: Session, llm: LLMClient, top: int = 3, min_score: int = 60, max_failures: int = 2
) -> BatchSummary:
    """Brief the best accounts that do not have a brief for their current facts yet."""
    summary = BatchSummary()
    consecutive = 0
    for account_id, _score in ranked_accounts(session, min_score):
        if summary.created >= top or consecutive >= max_failures:
            break
        try:
            result = build_brief(session, llm, account_id)
        except (LLMError, AgentError) as exc:
            session.rollback()
            log.warning("brief for account %s failed: %s", account_id, exc)
            summary.failed += 1
            consecutive += 1
            continue
        consecutive = 0
        if result.created:
            summary.created += 1
        else:
            summary.cached += 1
    return summary


@dataclass
class ApprovalResult:
    note_id: str
    already: bool


def compose_note(account_name: str, payload: dict) -> str:
    return (
        f"SignalDesk brief: {account_name}\n\n"
        f"{payload['narrative']}\n\n"
        f"{payload['facts']}\n\n"
        "--- DRAFT EMAIL (not sent) ---\n"
        f"{payload['email']}"
    )


def _review_key(kind: str, brief_event_id: int) -> str:
    return f"{kind}|{brief_event_id}"


def _find(session: Session, kind: str, brief_event_id: int) -> OutreachEvent | None:
    key = _review_key(kind, brief_event_id)
    return session.scalar(select(OutreachEvent).where(OutreachEvent.dedupe_key == key))


def _record(session: Session, kind: str, brief: OutreachEvent, payload: dict) -> OutreachEvent:
    existing = _find(session, kind, brief.id)
    if existing is not None:
        return existing
    event = OutreachEvent(
        account_id=brief.account_id,
        type=kind,
        dedupe_key=_review_key(kind, brief.id),
        payload={"brief_event_id": brief.id, **payload},
    )
    session.add(event)
    session.commit()
    return event


def pending_briefs(session: Session) -> list[OutreachEvent]:
    reviewed = set(
        session.scalars(
            select(OutreachEvent.dedupe_key).where(
                OutreachEvent.type.in_(("approved", "rejected"))
            )
        )
    )
    briefs = session.scalars(
        select(OutreachEvent).where(OutreachEvent.type == "brief").order_by(OutreachEvent.id)
    )
    return [
        b
        for b in briefs
        if _review_key("approved", b.id) not in reviewed
        and _review_key("rejected", b.id) not in reviewed
    ]


def reject_brief(session: Session, event_id: int) -> None:
    brief = session.get(OutreachEvent, event_id)
    if brief is None or brief.type != "brief":
        raise AgentError(f"no brief with id {event_id}")
    _record(session, "rejected", brief, {})


def approve_brief(
    session: Session, crm: CRMClient, event_id: int, allow_flagged: bool = False
) -> ApprovalResult:
    """Write the approved brief to the CRM as a note. Safe to call again after a failure."""
    brief = session.get(OutreachEvent, event_id)
    if brief is None or brief.type != "brief":
        raise AgentError(f"no brief with id {event_id}")
    if _find(session, "rejected", brief.id) is not None:
        raise AgentError("this brief was rejected")
    payload = brief.payload
    if payload.get("status") != "ready" and not allow_flagged:
        listed = "; ".join(payload.get("problems", []))
        raise AgentError(f"this brief has unresolved problems: {listed}")
    account = session.get(Account, brief.account_id)
    if not account.crm_id or account.crm_type != crm.name:
        raise AgentError(f"{account.name} is not synced to {crm.name} yet")
    synced = _find(session, "note_synced", brief.id)
    if synced is not None:
        return ApprovalResult(synced.payload["note_id"], already=True)
    _record(session, "approved", brief, {"override": payload.get("status") != "ready"})
    note_id = crm.create_note(account.crm_id, compose_note(account.name, payload))
    _record(session, "note_synced", brief, {"note_id": note_id})
    return ApprovalResult(note_id, already=False)