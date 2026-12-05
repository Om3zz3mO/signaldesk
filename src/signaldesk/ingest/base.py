import logging
import time
from dataclasses import dataclass
from datetime import datetime

import httpx
from tenacity import (
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

log = logging.getLogger(__name__)


@dataclass
class JobPost:
    source: str
    external_id: str
    company_name: str
    title: str
    description: str
    url: str | None = None
    location: str | None = None
    posted_at: datetime | None = None


class RetryableError(Exception):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


def _retry_after(resp: httpx.Response) -> float | None:
    try:
        return float(resp.headers.get("Retry-After", ""))
    except ValueError:
        return None


_backoff = wait_exponential_jitter(initial=1, max=30)


def _wait(retry_state) -> float:
    """Exponential backoff with jitter, but never shorter than Retry-After."""
    delay = _backoff(retry_state)
    exc = retry_state.outcome.exception()
    if isinstance(exc, RetryableError) and exc.retry_after:
        return max(delay, min(exc.retry_after, 60))
    return delay


class BaseIngester:
    source = "base"
    min_interval = 1.0  # seconds between requests

    def __init__(self, client=None, sleep=time.sleep, max_attempts=5, min_interval=None):
        self.client = client or httpx.Client(
            timeout=20, headers={"User-Agent": "signaldesk-portfolio/0.1"}
        )
        self._sleep = sleep
        self._max_attempts = max_attempts
        if min_interval is not None:
            self.min_interval = min_interval
        self._last_call = 0.0

    def _throttle(self) -> None:
        wait = self.min_interval - (time.monotonic() - self._last_call)
        if wait > 0:
            self._sleep(wait)
        self._last_call = time.monotonic()

    def get_json(self, url: str, params: dict | None = None):
        retrying = Retrying(
            stop=stop_after_attempt(self._max_attempts),
            wait=_wait,
            retry=retry_if_exception_type(RetryableError),
            sleep=self._sleep,
            reraise=True,
        )
        for attempt in retrying:
            with attempt:
                self._throttle()
                try:
                    resp = self.client.get(url, params=params)
                except httpx.TransportError as exc:
                    raise RetryableError(str(exc)) from exc
                if resp.status_code == 429 or resp.status_code >= 500:
                    log.warning("%s: HTTP %s, will retry", self.source, resp.status_code)
                    raise RetryableError(f"HTTP {resp.status_code}", _retry_after(resp))
                resp.raise_for_status()
                return resp.json()