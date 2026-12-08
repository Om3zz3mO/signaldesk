import argparse
import sys

from sqlalchemy.orm import Session

from signaldesk.alerts.dispatch import send_daily_alerts
from signaldesk.db.session import make_engine
from signaldesk.logging_config import setup_logging


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="print alerts, send nothing")
    args = parser.parse_args()
    setup_logging()
    with Session(make_engine()) as session:
        s = send_daily_alerts(session, dry_run=args.dry_run)
    for text in s.preview:
        print("---\n" + text)
    print(
        f"considered={s.considered} sent={s.sent} simulated={s.simulated} failed={s.failed} "
        f"no_rep={s.no_rep} already_alerted={s.already_alerted} previewed={len(s.preview)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())