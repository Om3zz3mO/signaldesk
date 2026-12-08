import sys

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from signaldesk.alerts.telegram import send_telegram
from signaldesk.db.models import PipelineRun
from signaldesk.db.session import make_engine
from signaldesk.staleness import is_stale


def main() -> int:
    with Session(make_engine()) as session:
        last = session.scalar(
            select(func.max(PipelineRun.finished_at)).where(
                PipelineRun.pipeline.like("ingest:%"),
                PipelineRun.status.in_(("success", "partial")),
            )
        )
    if not is_stale(last):
        print(f"fresh: last successful ingest {last}")
        return 0
    message = (
        f"SignalDesk: no successful ingest since {last or 'ever'}. "
        "The daily workflow may have stopped running."
    )
    print(message)
    send_telegram(message)
    return 1


if __name__ == "__main__":
    sys.exit(main())