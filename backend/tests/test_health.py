"""Task 1 baseline health check endpoint tests."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint_returns_ok_and_metadata():
    with TestClient(app) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert isinstance(body["shoe_id"], str) and len(body["shoe_id"]) > 0
        assert isinstance(body["version"], int) and body["version"] >= 1
        assert isinstance(body["ocr_state"], str)
