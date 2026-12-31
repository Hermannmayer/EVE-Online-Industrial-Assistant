"""验证 /api/system/release-memory 接口释放 DuckDB 并返回 ok。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes.system.diagnostics import router as diagnostics_router
from services.storage import history_parquet_store


def test_release_memory_endpoint(monkeypatch) -> None:
    calls: list[bool] = []
    monkeypatch.setattr(
        history_parquet_store,
        "release_idle_duckdb",
        lambda *, force=False: calls.append(bool(force)),
    )
    app = FastAPI()
    app.include_router(diagnostics_router, prefix="/api/system")
    client = TestClient(app)

    resp = client.post("/api/system/release-memory")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert calls == [True]
