import httpx
import pytest

from app.llm.chat import FakeChat, LLMError, OllamaChat


def client_for(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def make(handler, **kw):
    return OllamaChat(client=client_for(handler), sleep=lambda s: None, **kw)


def test_returns_message_content_and_sends_system_and_user():
    seen = {}

    def handler(req):
        seen["body"] = req.read().decode()
        return httpx.Response(200, json={"message": {"content": " إجابة "}})

    assert make(handler).complete("sys", "usr") == "إجابة"
    assert '"stream":false' in seen["body"].replace(" ", "")
    assert "sys" in seen["body"] and "usr" in seen["body"]


def test_retries_server_errors_then_succeeds():
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"message": {"content": "ok"}})

    assert make(handler).complete("s", "u") == "ok" and len(calls) == 3


def test_gives_up_after_retries():
    with pytest.raises(LLMError):
        make(lambda req: httpx.Response(500), retries=1).complete("s", "u")


def test_client_error_is_not_retried():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(400)

    with pytest.raises(LLMError):
        make(handler).complete("s", "u")
    assert len(calls) == 1


def test_empty_answer_is_an_error():
    with pytest.raises(LLMError):
        make(lambda req: httpx.Response(200, json={"message": {"content": "  "}})).complete("s", "u")


def test_fake_chat_records_prompts():
    f = FakeChat("x")
    assert f.complete("a", "b") == "x" and f.calls == [("a", "b")]
