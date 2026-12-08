from urllib.parse import urlparse

LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def check_local_url(url: str, suffix: str) -> str:
    """Only a local database whose name ends in `suffix` may be wiped by tests or benchmarks."""
    parsed = urlparse(url)
    database = parsed.path.lstrip("/")
    if parsed.hostname not in LOCAL_HOSTS:
        raise ValueError(f"refusing {parsed.hostname!r}: only localhost is allowed")
    if not database.endswith(suffix):
        raise ValueError(f"refusing database {database!r}: the name must end in {suffix!r}")
    return url