from datetime import UTC, datetime

from sqlalchemy import func, select

from signaldesk.alerts.dispatch import send_daily_alerts
from signaldesk.db.models import Account, AlertSent, OutreachEvent, Rep, Score, Signal
from signaldesk.demo import DEMO_NAME, demo_account, reset_demo, seed_demo

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)


class Outbox:
    def __init__(self):
        self.sent = []

    def __call__(self, text, chat_id=None):
        self.sent.append((text, chat_id))
        return True


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def add_rep(session):
    session.add(
        Rep(name="Me", telegram_chat_id="42", countries=["DE"], languages=[], capacity=5)
    )
    session.commit()


def test_seed_creates_a_scored_synthetic_account(session):
    account = seed_demo(session, now=NOW)
    assert account.name == DEMO_NAME
    assert (account.country, account.employee_count) == ("DE", 80)
    assert count(session, Signal) == 2
    # 30 + 25 signals, +10 recency, +15 for 20 to 500 employees, +10 for a DACH location
    assert session.scalars(select(Score)).one().score == 90


def test_seeding_twice_changes_nothing(session):
    seed_demo(session, now=NOW)
    seed_demo(session, now=NOW)
    assert (count(session, Account), count(session, Signal), count(session, Score)) == (1, 2, 1)


def test_the_demo_account_is_alerted_to_the_real_rep(session):
    add_rep(session)
    seed_demo(session, now=NOW)
    out = Outbox()
    summary = send_daily_alerts(session, send=out, today=NOW.date())
    assert (summary.sent, summary.simulated) == (1, 0)
    text, chat = out.sent[0]
    assert chat == "42"
    assert text.startswith(
        "Call Demo Antriebstechnik GmbH today: mentions TISAX, hiring a security role"
    )


def test_reset_clears_the_run_but_keeps_the_account(session):
    add_rep(session)
    account = seed_demo(session, now=NOW)
    send_daily_alerts(session, send=Outbox(), today=NOW.date())
    account.crm_id, account.crm_type, account.crm_hash = "001A", "salesforce", "abc"
    session.commit()
    counts = reset_demo(session)
    assert counts == {"outreach_events": 1, "alerts_sent": 1, "scores": 1, "signals": 2}
    for model in (Signal, Score, AlertSent, OutreachEvent):
        assert count(session, model) == 0
    kept = demo_account(session)
    assert (kept.crm_id, kept.crm_hash, kept.assigned_rep_id) == ("001A", None, None)


def test_reset_without_a_demo_account_does_nothing(session):
    assert reset_demo(session) == {}


def test_after_a_reset_the_demo_can_be_alerted_again(session):
    add_rep(session)
    seed_demo(session, now=NOW)
    send_daily_alerts(session, send=Outbox(), today=NOW.date())
    reset_demo(session)
    seed_demo(session, now=NOW)
    out = Outbox()
    assert send_daily_alerts(session, send=out, today=NOW.date()).sent == 1
    assert len(out.sent) == 1