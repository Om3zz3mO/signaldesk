import logging
import os
import time

import httpx
from tenacity import (
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

log = logging.getLogger(__name__)
MAX_LEN = 4000  # Telegram's limit is 4096 characters


class _Retry(Exception):
    pass


def send_telegram(
    text: str,
    token: str | None = None,
    chat_id: str | None = None,
    client: httpx.Client | None = None,
    sleep=time.sleep,
) -> bool:
    """Send a message. Never raises: an alert must not crash the thing it reports on."""
    token = token or os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        log.warning("telegram is not configured; alert not sent")
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    http = client or httpx.Client(timeout=10)
    try:
        retrying = Retrying(
            stop=stop_after_attempt(3),
            wait=wait_exponential_jitter(initial=1, max=10),
            retry=retry_if_exception_type(_Retry),
            sleep=sleep,
            reraise=True,
        )
        for attempt in retrying:
            with attempt:
                try:
                    resp = http.post(url, json={"chat_id": chat_id, "text": text[:MAX_LEN]})
                except httpx.TransportError as exc:
                    # Log only the type: the message can contain the URL, and so the token.
                    raise _Retry(type(exc).__name__) from None
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise _Retry(f"HTTP {resp.status_code}")
                if resp.status_code >= 400:
                    log.error("telegram rejected the message: HTTP %s", resp.status_code)
                    return False
                return True
    except _Retry as exc:
        log.error("telegram send failed after retries: %s", exc)
    return False