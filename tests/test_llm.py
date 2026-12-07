import json

import httpx
import pytest
import respx

from signaldesk.llm import (
    DEFAULT_ANTHROPIC_MODEL,
    AnthropicLLM,
    LLMError,
    OpenAICompatLLM,
    StubLLM,
    clean_output,
    llm_from_env,
)

ANTHROPIC = "https://api.anthropic.com/v1/messages"
COMPAT = "https://llm.example/v1/chat/completions"


def anthropic(**kwargs):
    return AnthropicLLM("sk-secret", model="m1", sleep=lambda s: None, **kwargs)


@respx.mock
def test_anthropic_request_shape_and_parsing():
    reply = {"content": [{"type": "text", "text": "Hello"}, {"type": "text", "text": " world"}]}
    route = respx.post(ANTHROPIC).mock(return_value=httpx.Response(200, json=reply))
    assert anthropic().complete("sys", "hi", max_tokens=50) == "Hello world"
    request = route.calls.last.request
    assert request.headers["x-api-key"] == "sk-secret"
    assert request.headers["anthropic-version"] == "2023-06-01"
    assert json.loads(request.content) == {
        "model": "m1",
        "max_tokens": 50,
        "system": "sys",
        "messages": [{"role": "user", "content": "hi"}],
    }


@respx.mock
def test_retries_429_then_succeeds():
    ok = httpx.Response(200, json={"content": [{"type": "text", "text": "fine"}]})
    route = respx.post(ANTHROPIC).mock(side_effect=[httpx.Response(429), ok])
    assert anthropic().complete("s", "u") == "fine"
    assert route.call_count == 2


@respx.mock
def test_gives_up_after_max_attempts():
    route = respx.post(ANTHROPIC).mock(return_value=httpx.Response(503))
    with pytest.raises(LLMError, match="unavailable"):
        anthropic(max_attempts=3).complete("s", "u")
    assert route.call_count == 3


@respx.mock
def test_client_errors_are_not_retried_and_never_leak_the_key():
    body = {"error": {"type": "authentication_error", "message": "invalid x-api-key"}}
    route = respx.post(ANTHROPIC).mock(return_value=httpx.Response(401, json=body))
    with pytest.raises(LLMError) as err:
        anthropic().complete("s", "u")
    assert "401" in str(err.value)
    assert "invalid x-api-key" in str(err.value)
    assert "sk-secret" not in str(err.value)
    assert route.call_count == 1


@respx.mock
def test_empty_answer_is_an_error():
    respx.post(ANTHROPIC).mock(return_value=httpx.Response(200, json={"content": []}))
    with pytest.raises(LLMError, match="empty"):
        anthropic().complete("s", "u")


@respx.mock
def test_openai_compatible_shape():
    reply = {"choices": [{"message": {"content": "```\nhi there\n```"}}]}
    route = respx.post(COMPAT).mock(return_value=httpx.Response(200, json=reply))
    llm = OpenAICompatLLM("https://llm.example/v1/", "k", "m", sleep=lambda s: None)
    assert llm.complete("sys", "hi", max_tokens=30) == "hi there"
    request = route.calls.last.request
    assert request.headers["authorization"] == "Bearer k"
    assert json.loads(request.content) == {
        "model": "m",
        "max_tokens": 30,
        "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}],
    }


@respx.mock
def test_openai_compatible_bad_shape():
    respx.post(COMPAT).mock(return_value=httpx.Response(200, json={"oops": 1}))
    llm = OpenAICompatLLM("https://llm.example/v1", "k", "m", sleep=lambda s: None)
    with pytest.raises(LLMError, match="unexpected"):
        llm.complete("s", "u")


def test_clean_output():
    assert clean_output("  text \n") == "text"
    assert clean_output("```text\nline 1\nline 2\n```") == "line 1\nline 2"
    assert clean_output(None) == ""


def test_stub_queue_records_calls_and_runs_out():
    llm = StubLLM(["a", LLMError("down")])
    assert llm.complete("s", "u") == "a"
    with pytest.raises(LLMError, match="down"):
        llm.complete("s2", "u2")
    with pytest.raises(LLMError, match="no more"):
        llm.complete("s3", "u3")
    assert [c[0] for c in llm.calls] == ["s", "s2", "s3"]


def test_llm_from_env(monkeypatch):
    for key in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(LLMError, match="LLM_PROVIDER"):
        llm_from_env()
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_API_KEY", "k")
    llm = llm_from_env()
    assert isinstance(llm, AnthropicLLM)
    assert llm.model == DEFAULT_ANTHROPIC_MODEL
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    with pytest.raises(LLMError, match="LLM_BASE_URL"):
        llm_from_env()
    monkeypatch.setenv("LLM_BASE_URL", "https://x.test/v1")
    monkeypatch.setenv("LLM_MODEL", "m")
    assert isinstance(llm_from_env(), OpenAICompatLLM)
    monkeypatch.setenv("LLM_PROVIDER", "nope")
    with pytest.raises(LLMError, match="unknown"):
        llm_from_env()


def test_clean_output_strips_reasoning_blocks():
    assert clean_output("<think>let me reason</think>\nThe answer") == "The answer"
    assert clean_output("<THINK>x\ny</THINK> done") == "done"



@respx.mock
def test_min_tokens_raises_the_request_limit():
    reply = {"choices": [{"message": {"content": "ok"}}]}
    route = respx.post(COMPAT).mock(return_value=httpx.Response(200, json=reply))
    llm = OpenAICompatLLM(
        "https://llm.example/v1", "k", "m", sleep=lambda s: None, min_tokens=1500
    )
    llm.complete("s", "u", max_tokens=400)
    assert json.loads(route.calls.last.request.content)["max_tokens"] == 1500


def test_llm_max_tokens_from_env(monkeypatch):
    for key in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL", "LLM_MAX_TOKENS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MAX_TOKENS", "1200")
    assert llm_from_env()._min_tokens == 1200
    monkeypatch.setenv("LLM_MAX_TOKENS", "lots")
    with pytest.raises(LLMError, match="whole number"):
        llm_from_env()


def test_clean_output_turns_non_breaking_hyphens_into_plain_ones():
    assert clean_output("posted 2026\u201112\u201105") == "posted 2026-12-05"