import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from signaldesk.db.models import (
    Account,
    AccountAlias,
    AlertSent,
    Base,
    FailedRecord,
    OutreachEvent,
    PipelineRun,
    Rep,
    Score,
    Signal,
)


@compiles(JSONB, "sqlite")
def _jsonb_as_json(type_, compiler, **kw):
    return "JSON"


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    models = (
        Account, AccountAlias, Signal, PipelineRun, FailedRecord, Score,
        Rep, AlertSent, OutreachEvent,
    )
    Base.metadata.create_all(engine, tables=[m.__table__ for m in models])
    with Session(engine) as s:
        yield s