"""Tests for the OpenRouter-backed integrated AI chatbot endpoints."""
from __future__ import annotations

import json
from typing import Any, Dict, List

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import routes_chat
from app.config import OPENROUTER_MODEL
from app.main import app


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_chat_status_unconfigured(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(routes_chat, "get_openrouter_api_key", lambda: "")
    resp = client.get("/api/chat/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["configured"] is False
    assert data["model"] == OPENROUTER_MODEL


def test_chat_status_configured(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(routes_chat, "get_openrouter_api_key", lambda: "sk-or-test-key")
    resp = client.get("/api/chat/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["configured"] is True
    assert data["model"] == OPENROUTER_MODEL


def test_chat_stream_requires_api_key(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(routes_chat, "get_openrouter_api_key", lambda: "")
    resp = client.post(
        "/api/chat/stream",
        json={"messages": [{"role": "user", "content": "What is TC?"}], "include_context": True},
    )
    assert resp.status_code == 503
    assert "OPENROUTER_API_KEY" in resp.json()["detail"]


def test_chat_stream_success_and_context_injection(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(routes_chat, "get_openrouter_api_key", lambda: "sk-or-test-key")

    captured_payload: Dict[str, Any] = {}

    class _FakeStreamResponse:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"Stand "}}]}'
            yield 'data: {"choices":[{"delta":{"content":"on 16 vs 10 at TC >= 0."}}]}'
            yield "data: [DONE]"

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def stream(self, method: str, url: str, json: Dict[str, Any], headers: Dict[str, str]):
            captured_payload["url"] = url
            captured_payload["json"] = json
            captured_payload["headers"] = headers
            return _FakeStreamResponse()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)

    resp = client.post(
        "/api/chat/stream",
        json={"messages": [{"role": "user", "content": "16 vs 10?"}], "include_context": True},
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]

    assert captured_payload["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert captured_payload["json"]["model"] == "deepseek/deepseek-v4.1-flash-1214"
    assert captured_payload["json"]["stream"] is True
    assert captured_payload["headers"]["Authorization"] == "Bearer sk-or-test-key"
    sys_msg = captured_payload["json"]["messages"][0]
    assert sys_msg["role"] == "system"
    assert "=== LIVE APP CONTEXT ===" in sys_msg["content"]

    deltas: List[str] = []
    saw_done = False
    for line in resp.text.splitlines():
        if not line.startswith("data:"):
            continue
        raw = line[5:].strip()
        if raw == "[DONE]":
            saw_done = True
            continue
        deltas.append(json.loads(raw)["delta"])

    assert "".join(deltas) == "Stand on 16 vs 10 at TC >= 0."
    assert saw_done is True


def test_chat_stream_upstream_error(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(routes_chat, "get_openrouter_api_key", lambda: "sk-or-bad-key")

    class _FakeErrorResponse:
        status_code = 401

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def aread(self):
            return b'{"error":{"message":"Invalid API key"}}'

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def stream(self, *args, **kwargs):
            return _FakeErrorResponse()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)

    resp = client.post(
        "/api/chat/stream",
        json={"messages": [{"role": "user", "content": "Hello"}], "include_context": False},
    )
    assert resp.status_code == 200
    assert "Invalid API key" in resp.text
