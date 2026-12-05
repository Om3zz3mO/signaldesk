import json
import logging

import httpx
import respx

from signaldesk.alerts.telegram import send_telegram
from signaldesk.logging_config import JsonFormatter, run_id_var, setup_logging

URL = "https://api.telegram.org/botTOKEN/sendMessage"


def send(text="hello"):
    return send_telegram(text, token="TOKEN", chat_id="42", sleep=lambda s: None)


@respx.mock
def test_send_success():
    route = respx.post(URL).mock(return_value=httpx.Response(200, json={"ok": True}))
    assert send() is True
    assert json.loads(route.calls.last.request.content) == {"chat_id": "42", "text": "hello"}


@respx.mock
def test_retries_on_server_error_then_succeeds():
    route = respx.post(URL).mock(
        side_effect=[httpx.Response(500), httpx.Response(200, json={"ok": True})]
    )
    assert send() is True
    assert route.call_count == 2


@respx.mock
def test_gives_up_quietly_after_three_attempts():
    route = respx.post(URL).mock(return_value=httpx.Response(503))
    assert send() is False
    assert route.call_count == 3


@respx.mock
def test_rejected_message_is_not_retried():
    route = respx.post(URL).mock(return_value=httpx.Response(400))
    assert send() is False
    assert route.call_count == 1


@respx.mock
def test_long_text_is_truncated():
    route = respx.post(URL).mock(return_value=httpx.Response(200, json={"ok": True}))
    send("a" * 10000)
    assert len(json.loads(route.calls.last.request.content)["text"]) == 4000


def test_missing_credentials_returns_false(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert send_telegram("x") is False


def test_json_formatter_includes_run_id():
    token = run_id_var.set("abc123")
    try:
        record = logging.LogRecord("t", logging.INFO, __file__, 1, "hello %s", ("world",), None)
        data = json.loads(JsonFormatter().format(record))
    finally:
        run_id_var.reset(token)
    assert data["run_id"] == "abc123"
    assert data["msg"] == "hello world"
    assert data["level"] == "INFO"


def test_setup_logging_sets_run_id_and_quiets_httpx():
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    try:
        run_id = setup_logging()
        assert run_id_var.get() == run_id
        assert logging.getLogger("httpx").level == logging.WARNING
    finally:
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)