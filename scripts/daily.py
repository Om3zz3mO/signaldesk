import logging
import sys

from sqlalchemy.orm import Session

from signaldesk.alerts.dispatch import send_daily_alerts
from signaldesk.alerts.telegram import send_telegram
from signaldesk.crm.poller import poll_opportunities
from signaldesk.crm.salesforce import SalesforceClient
from signaldesk.crm.sync import sync_accounts
from signaldesk.db.session import make_engine
from signaldesk.ingest.arbeitnow import ArbeitnowIngester
from signaldesk.logging_config import setup_logging
from signaldesk.pipeline import run_pipeline
from signaldesk.transform.score import score_all

log = logging.getLogger("daily")


def main() -> int:
    run_id = setup_logging()
    log.info("daily run starting")
    try:
        with Session(make_engine()) as session:
            crm = SalesforceClient.from_env()
            posts_iter = ArbeitnowIngester().fetch(max_pages=5)
            run = run_pipeline(session, posts_iter, source="arbeitnow")
            ingest_status, posts, new_signals = run.status, run.rows_in, run.rows_out
            new_scores = score_all(session)
            sync = sync_accounts(session, crm)
            sync_status, synced = sync.status, sync.rows_out
            alerts = send_daily_alerts(session)
            alerts_sent, alerts_failed = alerts.sent, alerts.failed
            alerts_simulated = alerts.simulated
            polled = poll_opportunities(session, crm)
            stage_changes = polled.new_events
    except Exception:
        log.exception("daily run failed")
        return 1  # the workflow's failure step sends the Telegram alert

    log.info(
        "daily run done: ingest=%s posts=%s new_signals=%s new_scores=%s sync=%s synced=%s "
        "alerts=%s alerts_simulated=%s alerts_failed=%s stage_changes=%s",
        ingest_status, posts, new_signals, new_scores, sync_status, synced,
        alerts_sent, alerts_simulated, alerts_failed, stage_changes,
    )
    if posts == 0:
        log.error("source returned no posts; treating this as a failure")
        return 1
    if sync_status == "failed":
        log.error("CRM sync failed completely")
        return 1
    if "partial" in (ingest_status, sync_status):
        send_telegram(
            f"SignalDesk warning: some records failed (ingest={ingest_status}, "
            f"sync={sync_status}, run {run_id}). Check the failed_records table."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())