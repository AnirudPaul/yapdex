import json

import httpx
import pytest

from repolens.semantic.ollama import OllamaClient, OllamaError


def _mock_transport(handler):
    return httpx.MockTransport(handler)


def test_generate_returns_response_text():
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/generate"
        body = json.loads(req.content)
        assert body["model"] == "qwen2.5:7b"
        assert body["prompt"].startswith("Summarize")
        assert body["format"] == "json"
        assert body["stream"] is False
        return httpx.Response(200, json={"response": '{"summary": "ok"}'})

    client = OllamaClient(
        base_url="http://localhost:11434",
        model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    out = client.generate_json("Summarize: foo()")
    assert out == '{"summary": "ok"}'


def test_generate_raises_on_http_error():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "broken"})

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    with pytest.raises(OllamaError):
        client.generate_json("anything")


def test_generate_raises_on_connection_error():
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    with pytest.raises(OllamaError):
        client.generate_json("anything")


def test_is_available_true_when_model_present():
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/tags"
        return httpx.Response(200, json={
            "models": [{"name": "qwen2.5:7b"}, {"name": "llama3:8b"}],
        })

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    assert client.is_available() is True


def test_is_available_false_when_unreachable():
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("nope")

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    assert client.is_available() is False


def test_is_available_false_when_model_missing():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"name": "llama3:8b"}]})

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    assert client.is_available() is False


def test_chat_returns_response_and_token_counts():
    import httpx

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/chat"
        return httpx.Response(200, json={
            "message": {"role": "assistant", "content": "hello back"},
            "prompt_eval_count": 7,
            "eval_count": 3,
        })

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=httpx.MockTransport(handler),
    )
    out = client.chat(messages=[{"role": "user", "content": "hi"}])
    assert out["message"]["content"] == "hello back"
    assert out["prompt_eval_count"] == 7
    assert out["eval_count"] == 3
