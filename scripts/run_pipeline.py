import logging
import sys

from sqlalchemy.orm import Session

from signaldesk.db.session import make_engine
from signaldesk.ingest.arbeitnow import ArbeitnowIngester
from signaldesk.pipeline import run_pipeline


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    with Session(make_engine()) as session:
        try:
            run = run_pipeline(
                session, ArbeitnowIngester().fetch(max_pages=5), source="arbeitnow"
            )
        except Exception:
            logging.exception("pipeline failed")
            return 1
        print(f"run {run.id}: {run.status}, posts={run.rows_in}, new signals={run.rows_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())