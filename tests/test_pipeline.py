from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from signaldesk.db.models import Account, AccountAlias, FailedRecord, PipelineRun, Signal
from signaldesk.ingest.base import JobPost
from signaldesk.pipeline import run_pipeline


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


def counts(session) -> tuple[int, int, int, int]:
    models = (Account, AccountAlias, Signal, FailedRecord)
    return tuple(session.scalar(select(func.count()).select_from(m)) for m in models)


def test_first_run_creates_accounts_and_signals(session):
    run = run_pipeline(session, POSTS, source="arbeitnow")
    assert run.status == "success"
    assert (run.rows_in, run.rows_out) == (4, 7)
    assert run.finished_at is not None
    # 2 accounts (Acme once, bakery skipped), 0 aliases, 7 signals, 0 failures
    assert counts(session) == (2, 0, 7, 0)


def test_running_twice_changes_nothing(session):
    run_pipeline(session, POSTS, source="arbeitnow")
    after_first = counts(session)
    second = run_pipeline(session, POSTS, source="arbeitnow")
    assert counts(session) == after_first
    assert second.rows_out == 0
    assert session.scalar(select(func.count()).select_from(PipelineRun)) == 2


def test_bad_record_is_logged_and_run_continues(session):
    bad = post("x", "!!", "Security Lead", "TISAX")
    run = run_pipeline(session, [bad, *POSTS], source="arbeitnow")
    assert run.status == "partial"
    assert counts(session) == (2, 0, 7, 1)
    failed = session.scalars(select(FailedRecord)).one()
    assert failed.payload["external_id"] == "x"
    assert "empty company name" in failed.error


def test_source_error_marks_run_failed_but_keeps_progress(session):
    def exploding():
        yield POSTS[0]
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        run_pipeline(session, exploding(), source="arbeitnow")
    run = session.scalars(select(PipelineRun)).one()
    assert run.status == "failed"
    assert "boom" in run.error
    assert counts(session)[2] == 3  # post 1's three signals were saved

def test_country_is_guessed_from_location(session):
    located = JobPost(
        source="arbeitnow",
        external_id="9",
        company_name="Zurich Cyber AG",
        title="Security Lead",
        description="TISAX",
        location="Zürich, Schweiz",
    )
    run_pipeline(session, [located], source="arbeitnow")
    assert session.scalar(select(Account.country)) == "CH"