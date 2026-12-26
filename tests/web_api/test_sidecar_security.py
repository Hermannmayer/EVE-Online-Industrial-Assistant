"""Sidecar 本地鉴权、CLI 参数与父进程看门狗回归。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from api import server
from api.app import create_app

_TOKEN = "sidecar-test-token"


def _client(tmp_path: Path, token: str | None = _TOKEN) -> TestClient:
    return TestClient(create_app(web_dist=tmp_path / "no-dist", app_token=token))


def test_api_without_token_returns_403(tmp_path: Path) -> None:
    """启用令牌后，普通 /api/* 请求缺少 X-App-Token 必须拒绝。"""
    with _client(tmp_path) as client:
        resp = client.get("/api/system/settings")
    assert resp.status_code == 403
    assert "X-App-Token" in resp.json()["detail"]


def test_api_with_wrong_token_returns_403(tmp_path: Path) -> None:
    """错误令牌不得通过本地 Sidecar 鉴权。"""
    with _client(tmp_path) as client:
        resp = client.get("/api/system/settings", headers={"X-App-Token": "wrong"})
    assert resp.status_code == 403


def test_api_with_correct_token_returns_200(tmp_path: Path) -> None:
    """匹配 X-App-Token 的请求正常进入路由。"""
    with _client(tmp_path) as client:
        resp = client.get("/api/system/settings", headers={"X-App-Token": _TOKEN})
    assert resp.status_code == 200


def test_health_check_needs_no_token(tmp_path: Path) -> None:
    """Sidecar 启动健康检查在鉴权开启时保持免令牌可访问。"""
    with _client(tmp_path) as client:
        resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_sidecar_cli_defaults_and_options() -> None:
    """CLI 默认仅监听回环动态端口，并支持一次性令牌与父进程 PID。"""
    parser = server._build_parser()
    defaults = parser.parse_args([])
    assert defaults.host == "127.0.0.1"
    assert defaults.port == 0
    assert defaults.token is None
    assert defaults.parent_pid is None
    parsed = parser.parse_args(["--host", "127.0.0.2", "--port", "43210", "--token", "t", "--parent-pid", "99"])
    assert (parsed.host, parsed.port, parsed.token, parsed.parent_pid) == ("127.0.0.2", 43210, "t", 99)


def test_parent_watchdog_requests_shutdown_when_parent_is_gone(monkeypatch: Any) -> None:
    """父进程消失时看门狗设置 uvicorn Server.should_exit，触发正常收尾。"""

    class _Server:
        should_exit = False

    monkeypatch.setattr(server, "_pid_is_alive", lambda _pid: False)
    target = _Server()
    thread = server._start_parent_watchdog(12345, target, interval_s=0.05)
    assert thread is not None
    thread.join(timeout=2.0)
    assert not thread.is_alive()
    assert target.should_exit is True
