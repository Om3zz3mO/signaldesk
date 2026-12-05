import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from signaldesk.crm.base import CRMClient, OpportunityChange
from signaldesk.db.models import Account, OutreachEvent, PipelineRun
from signaldesk.pipeline import _git_sha

log = logging.getLogger(__name__)

EVENT_TYPE = "opportunity_stage_changed"
OVERLAP = timedelta(minutes=5)
FIRST_LOOKBACK = timedelta(days=7)


@dataclass
class PollSummary:
    fetched: int = 0
    new_events: int = 0
    duplicates: int = 0
    unmatched: int = 0


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _since(session: Session, pipeline: str, now: datetime) -> datetime:
    last = session.scalar(
        select(func.max(PipelineRun.started_at)).where(
            PipelineRun.pipeline == pipeline, PipelineRun.status == "success"
        )
    )
    return _utc(last) - OVERLAP if last else now - FIRST_LOOKBACK


def _event_key(change: OpportunityChange) -> str:
    raw = f"{change.opportunity_id}|{change.stage}|{change.changed_at.isoformat()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def poll_opportunities(
    session: Session, crm: CRMClient, now: datetime | None = None
) -> PollSummary:
    """Record opportunity stage changes since the last successful poll. Safe to rerun."""
    now = now or datetime.now(UTC)
    pipeline = f"poll:{crm.name}"
    since = _since(session, pipeline, now)

    run = PipelineRun(pipeline=pipeline, status="running", git_sha=_git_sha(), started_at=now)
    session.add(run)
    session.commit()
    run_id = run.id

    summary = PollSummary()
    status, error = "success", None
    try:
        changes = crm.get_changed_opportunities(since)
        summary.fetched = len(changes)
        for change in changes:
            account = None
            if change.crm_account_id:
                account = session.scalar(
                    select(Account).where(
                        Account.crm_type == crm.name, Account.crm_id == change.crm_account_id
                    )
                )
            if account is None:
                summary.unmatched += 1
                continue
            session.add(
                OutreachEvent(
                    account_id=account.id,
                    type=EVENT_TYPE,
                    dedupe_key=_event_key(change),
                    payload={
                        "opportunity_id": change.opportunity_id,
                        "stage": change.stage,
                        "changed_at": change.changed_at.isoformat(),
                        "crm_account_id": change.crm_account_id,
                    },
                )
            )
            try:
                session.commit()
                summary.new_events += 1
            except IntegrityError:
                session.rollback()
                summary.duplicates += 1
    except Exception as exc:
        status, error = "failed", str(exc)[:2000]
        raise
    finally:
        session.rollback()
        run = session.get(PipelineRun, run_id)
        run.status = status
        run.error = error
        run.rows_in = summary.fetched
        run.rows_out = summary.new_events
        run.finished_at = datetime.now(UTC)
        session.commit()
        log.info(
            "poll run %s: %s (fetched=%s, new=%s, duplicates=%s, unmatched=%s)",
            run_id, status, summary.fetched, summary.new_events,
            summary.duplicates, summary.unmatched,
        )
    return summary