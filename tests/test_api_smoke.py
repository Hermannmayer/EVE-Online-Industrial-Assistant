"""FastAPI 极薄后端路由冒烟测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.app import create_app


def test_api_health_and_tool_listing() -> None:
    client = TestClient(create_app())
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True

    tools_resp = client.get("/api/ai/tools")
    assert tools_resp.status_code == 200
    names = {t["name"] for t in tools_resp.json()["items"]}
    assert "inventory.appraise" in names
    assert "market.snapshot" in names


def test_api_unknown_ai_tool_returns_404() -> None:
    client = TestClient(create_app())
    r = client.post("/api/ai/tools/nonexistent.tool", json={})
    assert r.status_code == 404
