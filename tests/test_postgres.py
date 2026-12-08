from datetime import UTC, date, datetime, timedelta

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from signaldesk.alerts.dispatch import send_daily_alerts
from signaldesk.crm.base import OpportunityChange
from signaldesk.crm.fake import FakeCRM
from signaldesk.crm.poller import poll_opportunities
from signaldesk.crm.sync import sync_accounts
from signaldesk.db.models import (
    Account,
    AccountAlias,
    AlertSent,
    Base,
    FailedRecord,
    OutreachEvent,
    Rep,
    Score,
    Signal,
)
from signaldesk.ingest.base import JobPost
from signaldesk.pipeline import run_pipeline
from signaldesk.transform.dedupe import resolve_account
from signaldesk.transform.score import score_all

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
REASONS = [{"rule": "tisax", "points": 30, "text": "mentions TISAX"}]


def post(ext_id, company, title, description):
    return JobPost(
        source="arbeitnow",
        external_id=ext_id,
        company_name=company,
        title=title,
        description=description,
        posted_at=datetime(2026, 11, 1, tzinfo=UTC),
    )


POSTS = [
    post("1", "Acme GmbH", "Security Lead", "Wir bauen TISAX und ISO 27001 auf."),
    post("2", "ACME Inc.", "Backend Developer", "SOC 2 audit experience."),
    post("3", "Mozilla", "Security Engineer", "Keep SOC 2 and ISMS documentation."),
    post("4", "Sunny Bakery", "Baker", "Fresh bread every day."),
]


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def row_counts(session) -> list[int]:
    return [count(session, m) for m in (Account, AccountAlias, Signal, FailedRecord)]


class Outbox:
    def __init__(self):
        self.sent = []

    def __call__(self, message, chat_id=None):
        self.sent.append((message, chat_id))
        return True


def add_scored(session, name, country, score):
    account = Account(
        signaldesk_id=f"id-{name}", name=name, name_norm=name.lower(), country=country
    )
    session.add(account)
    session.flush()
    session.add(Score(account_id=account.id, score=score, rules_version="v1", reasons=REASONS))
    session.commit()
    return account


def test_migrations_produce_exactly_the_models_schema(pg_engine):
    with pg_engine.connect() as conn:
        differences = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert differences == []


def test_prefix_indexes_exist_with_pattern_ops(pg_session):
    rows = pg_session.execute(
        text(
            "select indexname, indexdef from pg_indexes "
            "where tablename in ('accounts', 'account_aliases')"
        )
    ).all()
    definitions = {name: definition for name, definition in rows}
    assert "text_pattern_ops" in definitions["ix_accounts_name_norm_prefix"]
    assert "text_pattern_ops" in definitions["ix_account_aliases_alias_prefix"]
    assert "ix_accounts_crm" in definitions


def test_pipeline_twice_changes_nothing(pg_session):
    first = run_pipeline(pg_session, POSTS, source="arbeitnow")
    assert (first.status, first.rows_in, first.rows_out) == ("success", 4, 7)
    after_first = row_counts(pg_session)
    assert after_first == [2, 0, 7, 0]
    second = run_pipeline(pg_session, POSTS, source="arbeitnow")
    assert second.rows_out == 0
    assert row_counts(pg_session) == after_first


def test_fuzzy_dedupe_records_an_alias(pg_session):
    first, _ = resolve_account(pg_session, "Acme Logistics")
    second, created = resolve_account(pg_session, "Acme Logistic", source="hn")
    assert not created
    assert first.id == second.id
    assert pg_session.scalar(select(AccountAlias.alias)) == "acme logistic"


def test_scoring_twice_adds_nothing_on_jsonb(pg_session):
    run_pipeline(pg_session, POSTS, source="arbeitnow")
    assert score_all(pg_session) == 2
    assert score_all(pg_session) == 0
    reasons = pg_session.scalars(select(Score.reasons)).first()
    assert isinstance(reasons, list)
    assert reasons[0]["points"] > 0


def test_sync_is_idempotent_and_the_bulk_update_works(pg_session):
    run_pipeline(pg_session, POSTS, source="arbeitnow")
    score_all(pg_session)
    crm = FakeCRM()
    first = sync_accounts(pg_session, crm)
    assert (first.status, first.rows_in, first.rows_out) == ("success", 2, 2)
    again = sync_accounts(pg_session, crm)
    assert (again.rows_in, again.rows_out) == (0, 0)
    synced = select(func.count()).select_from(Account).where(Account.crm_id.is_not(None))
    assert pg_session.scalar(synced) == 2


def test_alerts_route_with_real_arrays_and_never_repeat(pg_session):
    pg_session.add_all(
        [
            Rep(name="de", telegram_chat_id="1", countries=["DE"], languages=[], capacity=5),
            Rep(name="glob", telegram_chat_id="2", countries=[], languages=[], capacity=5),
        ]
    )
    pg_session.commit()
    add_scored(pg_session, "Acme", "DE", 90)
    add_scored(pg_session, "Borg", "FR", 80)
    out = Outbox()
    today = date(2026, 12, 5)
    first = send_daily_alerts(pg_session, send=out, today=today)
    assert (first.sent, first.simulated) == (2, 0)
    routed = {message.split(" today")[0]: chat for message, chat in out.sent}
    assert routed == {"Call Acme": "1", "Call Borg": "2"}
    again = send_daily_alerts(pg_session, send=out, today=today + timedelta(days=30))
    assert (again.sent, again.already_alerted) == (0, 2)
    assert len(out.sent) == 2


def test_poller_duplicates_are_rejected_by_the_unique_key(pg_session):
    pg_session.add(
        Account(
            signaldesk_id="id-acme", name="acme", name_norm="acme",
            crm_type="fake", crm_id="001A",
        )
    )
    pg_session.commit()
    crm = FakeCRM()
    crm.changes = [OpportunityChange("006A", "001A", "Qualification", NOW)]
    first = poll_opportunities(pg_session, crm, now=NOW)
    second = poll_opportunities(pg_session, crm, now=NOW + timedelta(minutes=1))
    assert first.new_events == 1
    assert (second.new_events, second.duplicates) == (0, 1)
    events = select(func.count()).select_from(OutreachEvent)
    assert pg_session.scalar(events.where(OutreachEvent.type == "opportunity_stage_changed")) == 1


def test_unique_constraints_are_enforced(pg_session):
    account = add_scored(pg_session, "Acme", "DE", 90)
    rep = Rep(name="de", telegram_chat_id="1", countries=["DE"], languages=[], capacity=5)
    pg_session.add(rep)
    pg_session.commit()
    day = date(2026, 12, 5)
    pg_session.add(AlertSent(account_id=account.id, rep_id=rep.id, alert_date=day))
    pg_session.commit()
    pg_session.add(AlertSent(account_id=account.id, rep_id=rep.id, alert_date=day))
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()
    assert count(pg_session, AlertSent) == 1