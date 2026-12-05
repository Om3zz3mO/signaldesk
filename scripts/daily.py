import logging
import sys

from sqlalchemy.orm import Session

from signaldesk.alerts.telegram import send_telegram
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
            run = run_pipeline(
                session, ArbeitnowIngester().fetch(max_pages=5), source="arbeitnow"
            )
            status, posts, new_signals = run.status, run.rows_in, run.rows_out
            new_scores = score_all(session)
    except Exception:
        log.exception("daily run failed")
        return 1  # the workflow's failure step sends the Telegram alert

    log.info(
        "daily run done: status=%s posts=%s new_signals=%s new_scores=%s",
        status, posts, new_signals, new_scores,
    )
    if posts == 0:
        log.error("source returned no posts; treating this as a failure")
        return 1
    if status == "partial":
        send_telegram(
            f"SignalDesk warning: some posts failed to process (run {run_id}). "
            "Check the failed_records table."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())