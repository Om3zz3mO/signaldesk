from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from signaldesk.db.models import Account, Score, Signal

RULES_VERSION = "v1"

# One entry per signal type; each type counts once per account, however many posts mention it.
SIGNAL_POINTS: dict[str, tuple[int, str]] = {
    "iso27001": (30, "mentions ISO 27001"),
    "tisax": (30, "mentions TISAX"),
    "soc2": (25, "mentions SOC 2"),
    "security_role": (25, "hiring a security role"),
    "isms": (20, "mentions an ISMS"),
    "nis2": (15, "mentions NIS2"),
    "certification": (10, "preparing a security certification"),
}

DACH = {"DE", "AT", "CH"}
EU = DACH | {
    "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "GR", "HU", "IE", "IT", "LV",
    "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
}

# Normalized names of companies that sell compliance work rather than buy it. Edit freely.
VENDORS = {
    "kertos", "securance advisory", "secfix", "vanta", "drata", "sprinto",
    "thoropass", "scytale", "ig and h",
    "condukt", "forvis mazars", "stackworks", "sustaind",
}

RECENCY_DAYS = 30
RECENCY_MAX = 10


@dataclass
class ScoreResult:
    score: int
    reasons: list[dict]


def _reason(rule: str, points: int, text: str) -> dict:
    return {"rule": rule, "points": points, "text": text}


def compute_score(
    name_norm: str,
    signal_dates: dict[str, date],
    employee_count: int | None = None,
    country: str | None = None,
    today: date | None = None,
) -> ScoreResult:
    """Pure function: signal type -> newest date in, score and reasons out."""
    today = today or datetime.now(UTC).date()
    if name_norm in VENDORS:
        return ScoreResult(0, [_reason("vendor", 0, "vendor or consultancy, not a buyer")])

    reasons = [
        _reason(sig_type, points, text)
        for sig_type, (points, text) in SIGNAL_POINTS.items()
        if sig_type in signal_dates
    ]

    if signal_dates:
        age = max(0, (today - max(signal_dates.values())).days)
        points = round(RECENCY_MAX * (1 - age / RECENCY_DAYS))
        if points > 0:
            reasons.append(_reason("recency", points, f"newest signal {age} days old"))

    if employee_count is not None:
        if 20 <= employee_count <= 500:
            reasons.append(_reason("size", 15, "20 to 500 employees"))
        elif employee_count > 1000:
            reasons.append(_reason("size", -10, "over 1000 employees"))

    if country in DACH:
        reasons.append(_reason("location", 10, "DACH location"))
    elif country in EU:
        reasons.append(_reason("location", 5, "EU location"))

    reasons.sort(key=lambda r: (-r["points"], r["text"]))
    total = sum(r["points"] for r in reasons)
    return ScoreResult(max(0, min(100, total)), reasons)


def top_reasons(reasons: list[dict], n: int = 3) -> str:
    """The 'why' text for alerts: the n biggest positive reasons, minus recency."""
    positive = [r["text"] for r in reasons if r["points"] > 0 and r["rule"] != "recency"]
    return ", ".join(positive[:n])


def score_all(session: Session, now: datetime | None = None) -> int:
    """Score every account that has signals. Returns the number of NEW score rows.

    A new row is written only when the score, rules version or reasons changed,
    so running twice on the same day adds nothing.
    """
    now = now or datetime.now(UTC)
    today = now.date()
    inserted = 0
    for account in session.scalars(select(Account).order_by(Account.id)):
        rows = session.execute(
            select(Signal.type, Signal.detected_at).where(Signal.account_id == account.id)
        ).all()
        if not rows:
            continue
        newest: dict[str, date] = {}
        for sig_type, detected_at in rows:
            d = detected_at.date()
            if sig_type not in newest or d > newest[sig_type]:
                newest[sig_type] = d
        result = compute_score(
            account.name_norm, newest, account.employee_count, account.country, today
        )
        latest = session.scalar(
            select(Score).where(Score.account_id == account.id).order_by(Score.id.desc()).limit(1)
        )
        if (
            latest
            and latest.score == result.score
            and latest.rules_version == RULES_VERSION
            and latest.reasons == result.reasons
        ):
            continue
        session.add(
            Score(
                account_id=account.id,
                score=result.score,
                rules_version=RULES_VERSION,
                reasons=result.reasons,
            )
        )
        inserted += 1
    session.commit()
    return inserted