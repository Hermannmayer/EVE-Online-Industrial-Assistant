"""后台错峰预热与本地优雅退出端点回归测试。"""

from __future__ import annotations

import inspect

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from services.infra import startup_warmup


def test_warmup_defaults_and_task_list() -> None:
    """冷启动预热默认延迟 >= 5s，且移出重型的 pulse_overview / pulse_movers。"""
    from api.app import _build_default_warmup_tasks

    startup_warmup.register_warmup_tasks(_build_default_warmup_tasks())
    sig = inspect.signature(startup_warmup.start_background_warmup)
    assert float(sig.parameters["delay_s"].default) >= 5.0
    assert float(sig.parameters["step_gap_s"].default) >= 2.0
    labels = [label for label, _ in startup_warmup._build_warmup_tasks()]
    assert "/api/pulse/overview" not in labels
    assert "/api/pulse/movers" not in labels
    assert "/api/industry/plans" in labels


def test_wait_for_quiet_window_yields_when_foreground_is_active(monkeypatch: pytest.MonkeyPatch) -> None:
    """前台刚有请求时，_wait_for_quiet_window 应短睡让出 GIL。"""
    sleeps: list[float] = []
    clock = {"now": 100.0}

    def fake_monotonic() -> float:
        return clock["now"]

    def fake_sleep(sec: float) -> None:
        sleeps.append(sec)
        clock["now"] += sec

    monkeypatch.setattr(startup_warmup.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(startup_warmup.time, "sleep", fake_sleep)
    startup_warmup.mark_foreground_activity()
    waited = startup_warmup._wait_for_quiet_window(quiet_window_s=1.2, max_wait_s=5.0)
    assert waited >= 1.2
    assert sleeps and all(s <= 0.5 + 1e-9 for s in sleeps)


def test_system_shutdown_endpoint_token_guard_and_callback() -> None:
    """/api/system/shutdown 必须受 X-App-Token 保护并在合法请求时触发退出回调。"""
    called = {"count": 0}
    app = create_app(app_token="secret-token")
    app.state.request_shutdown = lambda: called.__setitem__("count", called["count"] + 1)
    with TestClient(app) as client:
        denied = client.post("/api/system/shutdown")
        assert denied.status_code == 403
        assert called["count"] == 0

        ok = client.post("/api/system/shutdown", headers={"X-App-Token": "secret-token"})
        assert ok.status_code == 200
        assert ok.json() == {"ok": True, "shutting_down": True}
        assert called["count"] == 1


def test_server_request_shutdown_triggers_broadcaster_and_should_exit() -> None:
    """验证 /api/system/shutdown 会关闭 SSE 广播器并置位 should_exit，避免关窗撞 700ms 超时。"""
    from types import SimpleNamespace

    from api import events

    broadcaster = events.get_broadcaster()
    broadcaster.reset_shutdown()
    fake_server = SimpleNamespace(should_exit=False)
    app = create_app(app_token="secret-token")

    def _request_shutdown() -> None:
        events.get_broadcaster().shutdown()
        fake_server.should_exit = True

    app.state.request_shutdown = _request_shutdown
    try:
        with TestClient(app) as client:
            resp = client.post("/api/system/shutdown", headers={"X-App-Token": "secret-token"})
            assert resp.status_code == 200
            assert resp.json() == {"ok": True, "shutting_down": True}
            assert broadcaster.is_shutting_down() is True
            assert fake_server.should_exit is True
    finally:
        broadcaster.reset_shutdown()
