from sqlalchemy import event, func, select

from signaldesk.crm.base import AccountRecord
from signaldesk.crm.fake import FakeCRM
from signaldesk.crm.sync import build_record, record_hash, sync_accounts
from signaldesk.db.models import Account, FailedRecord, Score

TISAX = [{"rule": "tisax", "points": 30, "text": "mentions TISAX"}]


def make(session, name, score):
    acc = Account(signaldesk_id=f"id-{name}", name=name, name_norm=name)
    session.add(acc)
    session.flush()
    session.add(Score(account_id=acc.id, score=score, rules_version="v1", reasons=TISAX))
    session.commit()
    return acc


def failed_count(session) -> int:
    return session.scalar(select(func.count()).select_from(FailedRecord))


def test_fake_crm_upsert_is_idempotent():
    crm = FakeCRM()
    rec = AccountRecord("id-1", "Acme", None, None, 50, "mentions TISAX", "v1")
    first = crm.upsert_accounts([rec])[0]
    again = crm.upsert_accounts([rec])[0]
    assert len(crm.accounts) == 1
    assert first.crm_id == again.crm_id


def test_record_hash_changes_only_when_content_changes():
    a = AccountRecord("id-1", "Acme", None, None, 50, "x", "v1")
    assert record_hash(a) == record_hash(AccountRecord("id-1", "Acme", None, None, 50, "x", "v1"))
    assert record_hash(a) != record_hash(AccountRecord("id-1", "Acme", None, None, 60, "x", "v1"))


def test_first_sync_sends_scored_accounts_and_skips_zero_scores(session):
    acme = make(session, "acme", 80)
    make(session, "kertos", 0)
    crm = FakeCRM()
    run = sync_accounts(session, crm)
    assert run.status == "success"
    assert (run.rows_in, run.rows_out) == (1, 1)
    assert list(crm.accounts) == ["id-acme"]
    session.refresh(acme)
    assert acme.crm_type == "fake"
    assert acme.crm_id == crm.accounts["id-acme"]["crm_id"]
    assert acme.crm_synced_at is not None


def test_second_sync_makes_no_crm_calls(session):
    make(session, "acme", 80)
    crm = FakeCRM()
    sync_accounts(session, crm)
    calls = crm.calls
    run = sync_accounts(session, crm)
    assert (run.rows_in, run.rows_out) == (0, 0)
    assert crm.calls == calls
    assert len(crm.accounts) == 1


def test_changed_score_resends_only_that_account(session):
    acme = make(session, "acme", 80)
    make(session, "mozilla", 70)
    crm = FakeCRM()
    sync_accounts(session, crm)
    session.add(Score(account_id=acme.id, score=90, rules_version="v1", reasons=TISAX))
    session.commit()
    run = sync_accounts(session, crm)
    assert (run.rows_in, run.rows_out) == (1, 1)
    assert crm.accounts["id-acme"]["score"] == 90
    assert len(crm.accounts) == 2


def test_rejected_account_is_logged_and_retried_next_run(session):
    make(session, "good", 80)
    make(session, "bad", 70)
    crm = FakeCRM(fail_ids={"id-bad"})
    run = sync_accounts(session, crm)
    assert run.status == "partial"
    assert (run.rows_in, run.rows_out) == (2, 1)
    assert failed_count(session) == 1
    crm.fail_ids.clear()
    retry = sync_accounts(session, crm)
    assert retry.status == "success"
    assert (retry.rows_in, retry.rows_out) == (1, 1)
    assert len(crm.accounts) == 2


def test_batches_are_chunked(session):
    for i in range(5):
        make(session, f"co{i}", 50)
    crm = FakeCRM()
    sync_accounts(session, crm, batch_size=2)
    assert crm.calls == 3
    assert len(crm.accounts) == 5


def test_crm_outage_marks_run_failed_and_keeps_accounts_pending(session):
    make(session, "acme", 80)
    make(session, "mozilla", 70)
    run = sync_accounts(session, FakeCRM(raise_on_call=True))
    assert run.status == "failed"
    assert (run.rows_in, run.rows_out) == (2, 0)
    assert failed_count(session) == 2
    assert session.scalar(select(func.count()).where(Account.crm_id.is_not(None))) == 0
    recovered = sync_accounts(session, FakeCRM())
    assert (recovered.rows_in, recovered.rows_out) == (2, 2)


def test_switching_crm_resends_everything(session):
    make(session, "acme", 80)
    sync_accounts(session, FakeCRM())

    class OtherCRM(FakeCRM):
        name = "other"

    run = sync_accounts(session, OtherCRM())
    assert (run.rows_in, run.rows_out) == (1, 1)


def test_build_record_uses_alert_style_reasons(session):
    acme = make(session, "acme", 80)
    score = session.scalars(select(Score)).one()
    assert build_record(acme, score).reasons == "mentions TISAX"


def test_score_dropping_to_zero_still_reaches_an_already_synced_account(session):
    acme = make(session, "acme", 80)
    crm = FakeCRM()
    sync_accounts(session, crm)
    session.add(Score(account_id=acme.id, score=0, rules_version="v1", reasons=[]))
    session.commit()
    run = sync_accounts(session, crm)
    assert (run.rows_in, run.rows_out) == (1, 1)
    assert crm.accounts["id-acme"]["score"] == 0

def test_sync_query_count_does_not_grow_with_accounts(session):
    for i in range(30):
        make(session, f"co{i:02d}", 50)
    statements = []
    event.listen(session.get_bind(), "before_cursor_execute", lambda *args: statements.append(1))
    run = sync_accounts(session, FakeCRM(), batch_size=10)
    assert run.rows_out == 30
    assert len(statements) < 15  # a per-account version needs well over 60