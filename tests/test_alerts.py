from datetime import date, timedelta

from sqlalchemy import event, func, select

from signaldesk.alerts.dispatch import send_daily_alerts
from signaldesk.db.models import Account, AlertSent, OutreachEvent, Rep, Score, Signal

TODAY = date(2026, 12, 5)
REASONS = [
    {"rule": "tisax", "points": 30, "text": "mentions TISAX"},
    {"rule": "security_role", "points": 25, "text": "hiring a security role"},
]


class Outbox:
    def __init__(self, ok=True):
        self.ok = ok
        self.sent = []

    def __call__(self, text, chat_id=None):
        self.sent.append((text, chat_id))
        return self.ok


def make_rep(session, name, countries, capacity=5, chat="auto", ooo=None):
    if chat == "auto":
        chat = f"chat-{name}"
    rep = Rep(
        name=name, countries=countries, languages=[], capacity=capacity,
        telegram_chat_id=chat, ooo_until=ooo,
    )
    session.add(rep)
    session.commit()
    return rep


def make_account(session, name, country, score, url=None, assigned=None):
    acc = Account(
        signaldesk_id=f"id-{name}", name=name, name_norm=name.lower(),
        country=country, assigned_rep_id=assigned,
    )
    session.add(acc)
    session.flush()
    session.add(Score(account_id=acc.id, score=score, rules_version="v1", reasons=REASONS))
    if url:
        session.add(
            Signal(
                account_id=acc.id, type="tisax", source="t", strength=30,
                evidence_url=url, dedupe_key=f"k-{name}",
            )
        )
    session.commit()
    return acc


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def names(outbox) -> list[str]:
    return [text.split(" today")[0] for text, _ in outbox.sent]


def test_best_accounts_first_and_capacity_respected(session):
    make_rep(session, "de", ["DE"], capacity=2)
    make_account(session, "low", "DE", 70)
    make_account(session, "top", "DE", 90)
    make_account(session, "mid", "DE", 80)
    out = Outbox()
    summary = send_daily_alerts(session, send=out, today=TODAY)
    assert (summary.sent, summary.no_rep) == (2, 1)
    assert names(out) == ["Call top", "Call mid"]


def test_rerun_same_day_sends_nothing(session):
    make_rep(session, "de", ["DE"])
    make_account(session, "acme", "DE", 80)
    out = Outbox()
    assert send_daily_alerts(session, send=out, today=TODAY).sent == 1
    again = send_daily_alerts(session, send=out, today=TODAY)
    assert (again.sent, again.already_alerted) == (0, 1)
    assert len(out.sent) == 1
    assert count(session, AlertSent) == 1


def test_below_threshold_is_skipped(session):
    make_rep(session, "de", ["DE"])
    make_account(session, "weak", "DE", 59)
    out = Outbox()
    summary = send_daily_alerts(session, send=out, today=TODAY)
    assert (summary.considered, out.sent) == (0, [])


def test_routes_by_country_with_global_fallback(session):
    make_rep(session, "de", ["DE"])
    make_rep(session, "nl", ["NL"])
    make_rep(session, "glob", [])
    make_account(session, "a-de", "DE", 90)
    make_account(session, "a-nl", "NL", 89)
    make_account(session, "a-none", None, 88)
    make_account(session, "a-us", "US", 87)
    out = Outbox()
    send_daily_alerts(session, send=out, today=TODAY)
    routed = {text.split(" today")[0]: chat for text, chat in out.sent}
    assert routed == {
        "Call a-de": "chat-de",
        "Call a-nl": "chat-nl",
        "Call a-none": "chat-glob",
        "Call a-us": "chat-glob",
    }


def test_out_of_office_rep_is_skipped(session):
    make_rep(session, "de", ["DE"], ooo=TODAY)
    make_rep(session, "glob", [])
    make_account(session, "acme", "DE", 90)
    out = Outbox()
    send_daily_alerts(session, send=out, today=TODAY)
    assert out.sent[0][1] == "chat-glob"


def test_failed_send_is_not_recorded_and_is_retried(session):
    make_rep(session, "de", ["DE"])
    make_account(session, "acme", "DE", 80)
    out = Outbox(ok=False)
    first = send_daily_alerts(session, send=out, today=TODAY)
    assert (first.sent, first.failed) == (0, 1)
    assert count(session, AlertSent) == 0
    out.ok = True
    second = send_daily_alerts(session, send=out, today=TODAY)
    assert second.sent == 1
    assert count(session, AlertSent) == 1
    assert len(out.sent) == 2


def test_dry_run_writes_and_sends_nothing(session):
    make_rep(session, "de", ["DE"])
    make_account(session, "acme", "DE", 80)
    out = Outbox()
    summary = send_daily_alerts(session, send=out, today=TODAY, dry_run=True)
    assert out.sent == []
    assert (summary.sent, len(summary.preview)) == (0, 1)
    assert count(session, AlertSent) == 0
    assert count(session, OutreachEvent) == 0

def test_message_content_for_a_real_rep(session):
    make_rep(session, "Me", ["DE"], chat="42")
    make_account(session, "Acme GmbH", "DE", 78, url="https://jobs.example/1")
    out = Outbox()
    send_daily_alerts(session, send=out, today=TODAY)
    text, chat = out.sent[0]
    assert chat == "42"
    assert text.startswith(
        "Call Acme GmbH today: mentions TISAX, hiring a security role. Score 78."
    )
    assert "Job post: https://jobs.example/1" in text


def test_fake_rep_alert_is_recorded_but_never_sent(session):
    rep = make_rep(session, "Anna", ["DE"], chat=None)
    acc = make_account(session, "Acme GmbH", "DE", 78)
    out = Outbox()
    summary = send_daily_alerts(session, send=out, today=TODAY)
    assert out.sent == []
    assert (summary.sent, summary.simulated) == (0, 1)
    assert count(session, AlertSent) == 1
    event = session.scalars(select(OutreachEvent)).one()
    assert event.payload["simulated"] is True
    assert event.payload["text"].startswith("[for Anna] Call Acme GmbH today:")
    session.refresh(acc)
    assert acc.assigned_rep_id == rep.id
    again = send_daily_alerts(session, send=out, today=TODAY + timedelta(days=1))
    assert (again.simulated, again.already_alerted) == (0, 1)


def test_simulated_alerts_use_up_the_reps_capacity(session):
    make_rep(session, "fake", ["DE"], capacity=1, chat=None)
    make_account(session, "first", "DE", 90)
    make_account(session, "second", "DE", 80)
    summary = send_daily_alerts(session, send=Outbox(), today=TODAY)
    assert (summary.simulated, summary.no_rep) == (1, 1)


def test_no_repeat_alert_unless_the_score_rose_by_ten(session):
    make_rep(session, "de", ["DE"])
    acc = make_account(session, "acme", "DE", 80)
    out = Outbox()
    send_daily_alerts(session, send=out, today=TODAY)
    later = TODAY + timedelta(days=60)
    assert send_daily_alerts(session, send=out, today=later).sent == 0
    session.add(Score(account_id=acc.id, score=89, rules_version="v1", reasons=REASONS))
    session.commit()
    assert send_daily_alerts(session, send=out, today=later).sent == 0  # +9 is not enough
    session.add(Score(account_id=acc.id, score=90, rules_version="v1", reasons=REASONS))
    session.commit()
    assert send_daily_alerts(session, send=out, today=later).sent == 1
    assert len(out.sent) == 2


def test_a_score_rise_on_the_same_day_does_not_alert_twice(session):
    make_rep(session, "de", ["DE"])
    acc = make_account(session, "acme", "DE", 70)
    out = Outbox()
    send_daily_alerts(session, send=out, today=TODAY)
    session.add(Score(account_id=acc.id, score=95, rules_version="v1", reasons=REASONS))
    session.commit()
    assert send_daily_alerts(session, send=out, today=TODAY).sent == 0
    assert len(out.sent) == 1


def test_assignment_and_event_are_recorded(session):
    rep = make_rep(session, "de", ["DE"])
    acc = make_account(session, "acme", "DE", 80)
    send_daily_alerts(session, send=Outbox(), today=TODAY)
    session.refresh(acc)
    assert acc.assigned_rep_id == rep.id
    event = session.scalars(select(OutreachEvent)).one()
    assert (event.type, event.payload["score"]) == ("alert", 80)


def test_existing_assignment_is_kept_while_rep_is_available(session):
    make_rep(session, "a", ["DE"])
    rep_b = make_rep(session, "b", ["DE"])
    make_account(session, "acme", "DE", 80, assigned=rep_b.id)
    out = Outbox()
    send_daily_alerts(session, send=out, today=TODAY)
    assert out.sent[0][1] == "chat-b"


def test_no_reps_configured(session):
    make_account(session, "acme", "DE", 80)
    out = Outbox()
    summary = send_daily_alerts(session, send=out, today=TODAY)
    assert (summary.sent, out.sent) == (0, [])


def test_full_reps_stop_the_scan_early(session):
    make_rep(session, "de", ["DE"], capacity=1)
    for i in range(30):
        make_account(session, f"co{i:02d}", "DE", 90 - i)
    statements = []
    event.listen(
        session.get_bind(),
        "before_cursor_execute",
        lambda conn, cursor, statement, parameters, context, many: statements.append(statement),
    )
    summary = send_daily_alerts(session, send=Outbox(), today=TODAY)
    assert (summary.sent, summary.considered, summary.no_rep) == (1, 30, 29)
    assert len(statements) < 30  # without the early exit this is about three per account