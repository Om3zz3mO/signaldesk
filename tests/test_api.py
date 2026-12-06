from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from signaldesk.api.main import app, get_session_factory
from signaldesk.db.models import PipelineRun


@pytest.fixture
def engine():
    # StaticPool: the request runs in another thread and must see the same in-memory database.
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    PipelineRun.__table__.create(engine)
    return engine


@pytest.fixture
def client(engine):
    app.dependency_overrides[get_session_factory] = lambda: (lambda: Session(engine))
    yield TestClient(app)
    app.dependency_overrides.clear()


def add_run(engine, pipeline, status, finished):
    with Session(engine) as session:
        session.add(PipelineRun(pipeline=pipeline, status=status, finished_at=finished))
        session.commit()


def test_live_needs_no_database():
    assert TestClient(app).get("/health/live").json() == {"status": "ok"}


def test_health_ok_with_empty_database(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "db": "ok", "last_ingest_success": None}


def test_health_reports_only_the_last_successful_ingest(client, engine):
    add_run(engine, "ingest:arbeitnow", "success", datetime(2026, 12, 5, 10, 0))
    add_run(engine, "ingest:arbeitnow", "failed", datetime(2026, 12, 5, 11, 0))
    add_run(engine, "sync:salesforce", "success", datetime(2026, 12, 5, 12, 0))
    assert client.get("/health").json()["last_ingest_success"] == "2026-12-05T10:00:00"


def test_health_returns_503_without_leaking_details():
    def broken():
        raise ConnectionError("password=hunter2 host=secret.example")

    app.dependency_overrides[get_session_factory] = lambda: broken
    try:
        resp = TestClient(app).get("/health")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 503
    assert resp.json() == {"status": "degraded", "db": "error"}
    assert "hunter2" not in resp.text