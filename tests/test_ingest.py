import httpx
import pytest
import respx

from signaldesk.ingest.arbeitnow import ArbeitnowIngester
from signaldesk.ingest.base import BaseIngester, RetryableError

URL = "https://example.test/api"


@respx.mock
def test_retries_on_429_and_honors_retry_after():
    route = respx.get(URL).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "2"}),
            httpx.Response(200, json={"ok": True}),
        ]
    )
    sleeps: list[float] = []
    ing = BaseIngester(sleep=sleeps.append, min_interval=0)
    assert ing.get_json(URL) == {"ok": True}
    assert route.call_count == 2
    assert any(s >= 2 for s in sleeps)


@respx.mock
def test_gives_up_after_max_attempts_on_5xx():
    route = respx.get(URL).mock(return_value=httpx.Response(503))
    ing = BaseIngester(sleep=lambda s: None, max_attempts=3, min_interval=0)
    with pytest.raises(RetryableError):
        ing.get_json(URL)
    assert route.call_count == 3


@respx.mock
def test_client_errors_are_not_retried():
    route = respx.get(URL).mock(return_value=httpx.Response(404))
    ing = BaseIngester(sleep=lambda s: None, min_interval=0)
    with pytest.raises(httpx.HTTPStatusError):
        ing.get_json(URL)
    assert route.call_count == 1


def test_parse_strips_html_and_handles_missing_fields():
    post = ArbeitnowIngester.parse(
        {
            "slug": "sec-lead-acme",
            "company_name": " Acme GmbH ",
            "title": "Security Lead",
            "description": "<p>ISO&nbsp;27001 &amp; TISAX</p>",
            "created_at": 1700000000,
        }
    )
    assert post is not None
    assert post.company_name == "Acme GmbH"
    assert "<p>" not in post.description
    assert "TISAX" in post.description
    assert post.posted_at is not None
    assert ArbeitnowIngester.parse({"title": "no slug or company"}) is None


@respx.mock
def test_fetch_pages_until_empty():
    item = {"slug": "a", "company_name": "Acme", "title": "T", "description": "d"}
    respx.get(ArbeitnowIngester.url).mock(
        side_effect=[
            httpx.Response(200, json={"data": [item]}),
            httpx.Response(200, json={"data": []}),
        ]
    )
    posts = list(ArbeitnowIngester(sleep=lambda s: None, min_interval=0).fetch(max_pages=5))
    assert [p.external_id for p in posts] == ["a"]