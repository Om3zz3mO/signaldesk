import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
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
from signaldesk.dbguard import check_local_url

ROOT = Path(__file__).resolve().parents[1]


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


@pytest.fixture(scope="session")
def pg_url():
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        if os.environ.get("REQUIRE_POSTGRES"):
            pytest.fail("REQUIRE_POSTGRES is set but TEST_DATABASE_URL is not")
        pytest.skip("set TEST_DATABASE_URL to run the Postgres tests")
    return check_local_url(url, "test")


@pytest.fixture(scope="session")
def pg_engine(pg_url):
    """A real Postgres, built by running the real migrations from an empty schema."""
    engine = create_engine(pg_url.replace("postgresql://", "postgresql+psycopg://", 1))
    with engine.begin() as conn:
        conn.execute(text("drop schema public cascade"))
        conn.execute(text("create schema public"))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    saved = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = pg_url  # env.py reads this; never leave it pointing at the test DB
    try:
        command.upgrade(config, "head")
    finally:
        if saved is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = saved
    yield engine
    engine.dispose()


@pytest.fixture
def pg_session(pg_engine):
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with pg_engine.begin() as conn:
        conn.execute(text(f"truncate table {tables} restart identity cascade"))
    with Session(pg_engine) as s:
        yield s