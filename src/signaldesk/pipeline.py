import logging
import os
import subprocess
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from signaldesk.db.models import FailedRecord, PipelineRun, Signal
from signaldesk.ingest.base import JobPost
from signaldesk.transform.dedupe import resolve_account
from signaldesk.transform.geo import guess_country
from signaldesk.transform.signals import extract_signals, make_dedupe_key

log = logging.getLogger(__name__)


def _git_sha() -> str | None:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha[:40]
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=5
        )
        return out.stdout.strip() or None
    except Exception:
        return None


def _process(session: Session, post: JobPost, only_with_signals: bool) -> int:
    """Handle one post. Returns the number of NEW signals inserted."""
    signals = extract_signals(post.title, post.description)
    if not signals and only_with_signals:
        return 0
    account, _ = resolve_account(
        session,
        post.company_name,
        source=post.source,
        country=guess_country(post.location),
    )
    inserted = 0
    for s in signals:
        key = make_dedupe_key(post.source, post.external_id, s.type)
        if session.scalar(select(Signal.id).where(Signal.dedupe_key == key)) is not None:
            continue
        session.add(
            Signal(
                account_id=account.id,
                type=s.type,
                source=post.source,
                strength=s.strength,
                evidence_text=s.evidence_text,
                evidence_url=post.url,
                detected_at=post.posted_at or datetime.now(UTC),
                dedupe_key=key,
            )
        )
        inserted += 1
    return inserted


def run_pipeline(
    session: Session,
    posts: Iterable[JobPost],
    source: str,
    only_with_signals: bool = True,
) -> PipelineRun:
    run = PipelineRun(pipeline=f"ingest:{source}", status="running", git_sha=_git_sha())
    session.add(run)
    session.commit()
    run_id = run.id
    log.info("run %s started (%s)", run_id, source)

    rows_in = rows_out = failures = 0
    status, error = "success", None
    try:
        for post in posts:
            rows_in += 1
            try:
                rows_out += _process(session, post, only_with_signals)
                session.commit()
            except Exception as exc:
                session.rollback()
                failures += 1
                log.warning("run %s: post %s failed: %s", run_id, post.external_id, exc)
                session.add(
                    FailedRecord(
                        pipeline_run_id=run_id,
                        source=post.source,
                        payload={
                            "external_id": post.external_id,
                            "company": post.company_name,
                            "title": post.title,
                        },
                        error=str(exc)[:1000],
                    )
                )
                session.commit()
        if failures:
            status = "partial"
    except Exception as exc:
        status, error = "failed", str(exc)[:2000]
        raise
    finally:
        session.rollback()
        run = session.get(PipelineRun, run_id)
        run.status = status
        run.error = error
        run.rows_in = rows_in
        run.rows_out = rows_out
        run.finished_at = datetime.now(UTC)
        session.commit()
        log.info(
            "run %s finished: %s (in=%s, new signals=%s, failed=%s)",
            run_id, status, rows_in, rows_out, failures,
        )
    return run