from datetime import UTC, datetime, timedelta

from signaldesk.staleness import is_stale

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def test_never_run_is_stale():
    assert is_stale(None, NOW)


def test_recent_run_is_fresh():
    assert not is_stale(NOW - timedelta(hours=35), NOW)


def test_old_run_is_stale():
    assert is_stale(NOW - timedelta(hours=37), NOW)


def test_exactly_at_the_limit_is_not_stale():
    assert not is_stale(NOW - timedelta(hours=36), NOW)


def test_naive_timestamps_are_read_as_utc():
    assert not is_stale(datetime(2026, 12, 8, 0, 0), NOW)