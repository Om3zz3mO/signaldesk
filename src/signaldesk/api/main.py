import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from signaldesk.db.models import PipelineRun
from signaldesk.db.session import make_engine

log = logging.getLogger(__name__)

app = FastAPI(title="SignalDesk", docs_url=None, redoc_url=None, openapi_url=None)


@lru_cache
def _engine():
    return make_engine()


def get_session_factory() -> Callable[[], AbstractContextManager[Session]]:
    return lambda: Session(_engine())


SessionFactory = Annotated[
    Callable[[], AbstractContextManager[Session]], Depends(get_session_factory)
]


@app.get("/health/live")
def live() -> dict:
    """The process is up. Touches nothing else, so Render can poll it without waking Neon."""
    return {"status": "ok"}


@app.get("/health")
def health(response: Response, factory: SessionFactory) -> dict:
    """Checks the database and reports when the last ingest succeeded."""
    try:
        with factory() as session:
            session.execute(text("select 1"))
            last = session.scalar(
                select(func.max(PipelineRun.finished_at)).where(
                    PipelineRun.pipeline.like("ingest:%"),
                    PipelineRun.status.in_(("success", "partial")),
                )
            )
    except Exception:
        log.exception("health check failed")
        response.status_code = 503
        return {"status": "degraded", "db": "error"}  # no details: this endpoint is public
    return {
        "status": "ok",
        "db": "ok",
        "last_ingest_success": last.isoformat() if last else None,
    }