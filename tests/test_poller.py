from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from signaldesk.crm.base import OpportunityChange
from signaldesk.crm.fake import FakeCRM
from signaldesk.crm.poller import EVENT_TYPE, poll_opportunities
from signaldesk.db.models import Account, OutreachEvent, PipelineRun

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


class SpyCRM(FakeCRM):
    def __init__(self):
        super().__init__()
        self.seen = []

    def get_changed_opportunities(self, since):
        self.seen.append(since)
        return super().get_changed_opportunities(since)


class DownCRM(FakeCRM):
    def get_changed_opportunities(self, since):
        raise ConnectionError("CRM unavailable")


def make_account(session, name="acme", crm_id="001A"):
    acc = Account(
        signaldesk_id=f"id-{name}", name=name, name_norm=name, crm_type="fake", crm_id=crm_id
    )
    session.add(acc)
    session.commit()
    return acc


def change(opp, account, stage, minutes_ago=0):
    return OpportunityChange(opp, account, stage, NOW - timedelta(minutes=minutes_ago))


def events(session):
    return session.scalars(select(OutreachEvent).where(OutreachEvent.type == EVENT_TYPE)).all()


def test_stage_change_creates_an_event(session):
    acc = make_account(session)
    crm = FakeCRM()
    crm.changes = [change("006A", "001A", "Qualification", 10)]
    summary = poll_opportunities(session, crm, now=NOW)
    assert (summary.fetched, summary.new_events) == (1, 1)
    event = events(session)[0]
    assert event.account_id == acc.id
    assert event.payload["stage"] == "Qualification"
    assert event.payload["opportunity_id"] == "006A"


def test_overlap_refetch_creates_no_duplicates(session):
    make_account(session)
    crm = FakeCRM()
    crm.changes = [change("006A", "001A", "Qualification", 0)]
    poll_opportunities(session, crm, now=NOW)
    again = poll_opportunities(session, crm, now=NOW + timedelta(minutes=1))
    assert (again.fetched, again.new_events, again.duplicates) == (1, 0, 1)
    assert len(events(session)) == 1


def test_changes_for_unknown_accounts_are_skipped(session):
    make_account(session)
    crm = FakeCRM()
    crm.changes = [
        change("006A", "001Z", "Qualification"),
        change("006B", None, "Prospecting"),
    ]
    summary = poll_opportunities(session, crm, now=NOW)
    assert (summary.fetched, summary.unmatched, summary.new_events) == (2, 2, 0)
    assert events(session) == []


def test_each_stage_move_is_its_own_event(session):
    make_account(session)
    crm = FakeCRM()
    crm.changes = [
        change("006A", "001A", "Qualification", 30),
        change("006A", "001A", "Proposal", 5),
    ]
    assert poll_opportunities(session, crm, now=NOW).new_events == 2
    assert [e.payload["stage"] for e in events(session)] == ["Qualification", "Proposal"]


def test_watermark_is_last_successful_run_minus_overlap(session):
    make_account(session)
    crm = SpyCRM()
    poll_opportunities(session, crm, now=NOW)
    poll_opportunities(session, crm, now=NOW + timedelta(hours=1))
    assert crm.seen[0] == NOW - timedelta(days=7)
    assert crm.seen[1] == NOW - timedelta(minutes=5)


def test_failed_poll_does_not_move_the_watermark(session):
    make_account(session)
    with pytest.raises(ConnectionError):
        poll_opportunities(session, DownCRM(), now=NOW)
    run = session.scalars(select(PipelineRun)).one()
    assert run.status == "failed"
    assert "unavailable" in run.error
    crm = SpyCRM()
    later = NOW + timedelta(hours=1)
    poll_opportunities(session, crm, now=later)
    assert crm.seen[0] == later - timedelta(days=7)