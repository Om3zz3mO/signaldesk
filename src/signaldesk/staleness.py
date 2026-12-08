from datetime import UTC, datetime, timedelta


def is_stale(last: datetime | None, now: datetime | None = None, max_age_hours: int = 36) -> bool:
    """True when there has never been a successful run, or the last one is too old."""
    if last is None:
        return True
    now = now or datetime.now(UTC)
    if last.tzinfo is None:
        last = last.replace(tzinfo=UTC)
    return now - last > timedelta(hours=max_age_hours)