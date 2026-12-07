import hashlib
import json
import logging
from dataclasses import asdict
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from signaldesk.crm.base import AccountRecord, CRMClient
from signaldesk.db.models import Account, FailedRecord, PipelineRun, Score
from signaldesk.pipeline import _git_sha
from signaldesk.transform.score import top_reasons

log = logging.getLogger(__name__)


def build_record(account: Account, score: Score) -> AccountRecord:
    return AccountRecord(
        signaldesk_id=account.signaldesk_id,
        name=account.name,
        domain=account.domain,
        country=account.country,
        score=score.score,
        reasons=top_reasons(score.reasons),
        rules_version=score.rules_version,
    )


def record_hash(record: AccountRecord) -> str:
    payload = json.dumps(asdict(record), sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def latest_scores(session: Session) -> list[tuple[Account, Score]]:
    newest = select(func.max(Score.id)).group_by(Score.account_id)
    stmt = (
        select(Account, Score)
        .join(Score, Score.account_id == Account.id)
        .where(Score.id.in_(newest))
        .order_by(Account.id)
    )
    return [(account, score) for account, score in session.execute(stmt).all()]

def latest_score_rows(session: Session):
    """Like latest_scores, but plain rows instead of ORM objects: nothing to expire or reload."""
    newest = select(func.max(Score.id)).group_by(Score.account_id)
    stmt = (
        select(
            Account.id,
            Account.signaldesk_id,
            Account.name,
            Account.domain,
            Account.country,
            Account.crm_id,
            Account.crm_type,
            Account.crm_hash,
            Score.score,
            Score.rules_version,
            Score.reasons,
        )
        .join(Score, Score.account_id == Account.id)
        .where(Score.id.in_(newest))
        .order_by(Account.id)
    )
    return session.execute(stmt).all()


def _record_failure(session: Session, run_id: int, crm: CRMClient, rec: AccountRecord, error):
    session.add(
        FailedRecord(
            pipeline_run_id=run_id,
            source=f"sync:{crm.name}",
            payload={"signaldesk_id": rec.signaldesk_id, "name": rec.name},
            error=str(error)[:1000],
        )
    )


def sync_accounts(
    session: Session,
    crm: CRMClient,
    batch_size: int = 200,
    min_score: int = 1,
) -> PipelineRun:
    """Push new or changed scored accounts to the CRM. Safe to run any number of times."""
    run = PipelineRun(pipeline=f"sync:{crm.name}", status="running", git_sha=_git_sha())
    session.add(run)
    session.commit()
    run_id = run.id

    pending: list[tuple[int, AccountRecord, str]] = []
    skipped = sent = failed = 0
    error = None
    status = "success"
    try:
        for row in latest_score_rows(session):
            already_synced = bool(row.crm_id and row.crm_type == crm.name)
            if row.score < min_score and not already_synced:
                continue
            rec = build_record(row, row)  # one row carries both the account and the score fields
            digest = record_hash(rec)
            if already_synced and row.crm_hash == digest:
                skipped += 1
            else:
                pending.append((row.id, rec, digest))

        for start in range(0, len(pending), batch_size):
            chunk = pending[start : start + batch_size]
            try:
                outcomes = crm.upsert_accounts([rec for _, rec, _ in chunk])
            except Exception as exc:
                session.rollback()
                log.warning("sync run %s: batch failed: %s", run_id, exc)
                for _, rec, _ in chunk:
                    _record_failure(session, run_id, crm, rec, exc)
                failed += len(chunk)
                session.commit()
                continue

            by_id = {o.signaldesk_id: o for o in outcomes}
            now = datetime.now(UTC)
            updates = []
            for account_id, rec, digest in chunk:
                outcome = by_id.get(rec.signaldesk_id)
                if outcome and outcome.ok:
                    updates.append(
                        {
                            "id": account_id,
                            "crm_type": crm.name,
                            "crm_id": outcome.crm_id,
                            "crm_hash": digest,
                            "crm_synced_at": now,
                        }
                    )
                    sent += 1
                else:
                    reason = outcome.error if outcome else "no result returned"
                    _record_failure(session, run_id, crm, rec, reason)
                    failed += 1
            if updates:
                session.execute(update(Account), updates)  # one bulk UPDATE by primary key
            session.commit()

        if failed:
            status = "failed" if sent == 0 else "partial"
    except Exception as exc:
        status, error = "failed", str(exc)[:2000]
        raise
    finally:
        session.rollback()
        run = session.get(PipelineRun, run_id)
        run.status = status
        run.error = error
        run.rows_in = len(pending)
        run.rows_out = sent
        run.finished_at = datetime.now(UTC)
        session.commit()
        log.info(
            "sync run %s: %s (sent=%s, unchanged=%s, failed=%s)",
            run_id, status, sent, skipped, failed,
        )
    return run