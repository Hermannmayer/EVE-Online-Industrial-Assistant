"""Sidecar 本地鉴权、CLI 参数与父进程看门狗回归。"""

from __future__ import annotations

import json
import socket
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import server
from api.app import create_app
from services.infra import schema_migrations

_TOKEN = "sidecar-test-token"


def _client(tmp_path: Path, token: str | None = _TOKEN) -> TestClient:
    return TestClient(create_app(web_dist=tmp_path / "no-dist", app_token=token))


def _spa_client(tmp_path: Path) -> TestClient:
    """构造带真实 dist 目录与 dist 外 pyproject.toml 的 SPA 托管客户端。"""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(
        '<!doctype html><html lang="zh-CN" data-theme="rhine-lab-dark" data-accent="orange">'
        "<head></head><body></body></html>",
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "outside-dist"\n', encoding="utf-8")
    return TestClient(create_app(web_dist=dist))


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


def test_ready_signal_is_emitted_only_after_port_accepts_connections(monkeypatch: Any, capsys: Any) -> None:
    """ready JSON 输出时监听端口必须已可建立 TCP 连接。"""
    import api.app as api_app_module

    servers: list[Any] = []
    connected_ports: list[int] = []
    original_announce = server._announce_ready

    def _announce_and_probe(port: int) -> None:
        original_announce(port)
        with socket.create_connection(("127.0.0.1", port), timeout=2.0):
            connected_ports.append(port)
        servers[0].should_exit = True

    monkeypatch.setattr(server, "_announce_ready", _announce_and_probe)
    monkeypatch.setattr(server, "_ensure_web_dist", lambda *, rebuild=False: None)
    monkeypatch.setattr(server, "_cleanup_runtime", lambda: None)
    monkeypatch.setattr(server, "_start_parent_watchdog", lambda parent_pid, srv, **kwargs: servers.append(srv))
    monkeypatch.setattr(api_app_module, "create_app", lambda *, app_token=None: FastAPI())
    monkeypatch.setattr(schema_migrations, "ensure_all_schemas", lambda: None)

    server.main(["--host", "127.0.0.1", "--port", "0"])

    assert connected_ports, "ready 输出时端口不可连"
    payloads = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    assert payloads == [{"ready": True, "port": connected_ports[0]}]


@pytest.mark.parametrize("path", ["/%2e%2e/pyproject.toml", "/..%2fpyproject.toml"])
def test_spa_fallback_blocks_path_traversal(tmp_path: Path, path: str) -> None:
    """编码后的 .. 穿越不得读出 dist 目录之外的文件。"""
    with _spa_client(tmp_path) as client:
        resp = client.get(path)
    assert resp.status_code == 404
    assert "outside-dist" not in resp.text


@pytest.mark.parametrize("origin", ["https://evil.example", "http://127.0.0.1.evil.example"])
def test_cors_rejects_non_loopback_origin(tmp_path: Path, origin: str) -> None:
    """非回环来源不得获得 CORS 放行响应头。"""
    with _client(tmp_path, None) as client:
        simple = client.get("/api/health", headers={"Origin": origin})
        preflight = client.options(
            "/api/health",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
        )
    assert "access-control-allow-origin" not in simple.headers
    assert "access-control-allow-origin" not in preflight.headers


@pytest.mark.parametrize("origin", ["http://127.0.0.1:5173", "http://localhost", "https://127.0.0.1:8443"])
def test_cors_allows_loopback_origin(tmp_path: Path, origin: str) -> None:
    """回环 http/https 来源（含可选端口）保持 CORS 放行。"""
    with _client(tmp_path, None) as client:
        resp = client.get("/api/health", headers={"Origin": origin})
    assert resp.headers.get("access-control-allow-origin") == origin
