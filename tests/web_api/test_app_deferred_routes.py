"""FastAPI 延迟路由挂载回归测试：并发首请求不 404、spa_fallback 不吞噬、openapi 完整且幂等。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from api.app import create_app


def test_deferred_routes_load_safely_on_concurrent_first_request(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text(
        '<!doctype html><html data-theme="rhine-lab-dark" data-accent="orange"><head></head><body>ok</body></html>',
        encoding="utf-8",
    )

    app = create_app(web_dist=dist_dir)
    assert app.state.deferred_routes_loaded() is False
    client = TestClient(app)

    def _hit(path: str) -> int:
        return int(client.get(path).status_code)

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(_hit, ["/api/ai/tools", "/api/ai/tools", "/api/health", "/api/ai/prompt-preview"]))

    assert all(code == 200 for code in statuses), f"并发首请求出现非 200: {statuses}"
    assert app.state.deferred_routes_loaded() is True
    assert client.get("/dashboard").status_code == 200
    assert client.get("/api/not-exists-xyz").status_code == 404


def test_deferred_routes_openapi_and_idempotency() -> None:
    app = create_app()
    assert app.state.deferred_routes_loaded() is False

    schema = app.openapi()
    assert app.state.deferred_routes_loaded() is True
    assert "/api/ai/tools" in schema.get("paths", {})
    assert "/api/industry/plans" in schema.get("paths", {})

    route_count_before = len(app.router.routes)
    app.state.ensure_deferred_routes()
    app.state.ensure_deferred_routes()
    assert len(app.router.routes) == route_count_before
