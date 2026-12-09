from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from signaldesk.db.models import Account, AlertSent, OutreachEvent, Score, Signal
from signaldesk.transform.dedupe import resolve_account
from signaldesk.transform.normalize import account_key
from signaldesk.transform.score import score_all
from signaldesk.transform.signals import make_dedupe_key

DEMO_NAME = "Demo Antriebstechnik GmbH"
DEMO_DOMAIN = "demo-antriebstechnik.example"
DEMO_SOURCE = "demo"
# (signal type, strength, evidence text): fictional, with a fictional job URL
DEMO_SIGNALS = (
    ("tisax", 30, "Aufbau des TISAX-Labels für den Standort Stuttgart"),
    ("security_role", 25, "Security Lead (m/w/d)"),
)


def demo_account(session: Session) -> Account | None:
    key = account_key(DEMO_NAME, DEMO_DOMAIN)
    return session.scalar(select(Account).where(Account.signaldesk_id == key))


def seed_demo(session: Session, now: datetime | None = None) -> Account:
    """Create (or refresh) one synthetic account with two signals, then score. Safe to repeat."""
    now = now or datetime.now(UTC)
    account, _ = resolve_account(
        session, DEMO_NAME, domain=DEMO_DOMAIN, source=DEMO_SOURCE, country="DE"
    )
    account.employee_count = 80
    for index, (signal_type, strength, text) in enumerate(DEMO_SIGNALS, start=1):
        key = make_dedupe_key(DEMO_SOURCE, f"post-{index}", signal_type)
        if session.scalar(select(Signal.id).where(Signal.dedupe_key == key)) is None:
            session.add(
                Signal(
                    account_id=account.id,
                    type=signal_type,
                    source=DEMO_SOURCE,
                    strength=strength,
                    evidence_text=text,
                    evidence_url=f"https://jobs.example/demo/{index}",
                    detected_at=now,
                    dedupe_key=key,
                )
            )
    session.commit()
    score_all(session, now=now)
    return demo_account(session)


def reset_demo(session: Session) -> dict[str, int]:
    """Remove what a demo run created. The account row stays, so Salesforce keeps one record."""
    account = demo_account(session)
    if account is None:
        return {}
    counts = {}
    for model in (OutreachEvent, AlertSent, Score, Signal):
        result = session.execute(delete(model).where(model.account_id == account.id))
        counts[model.__tablename__] = result.rowcount
    account.assigned_rep_id = None
    account.crm_hash = None  # forces the next sync to send it again
    session.commit()
    return counts