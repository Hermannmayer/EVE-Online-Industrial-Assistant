"""scripts/start_dev.py 交互循环与 r 热重启单测。"""

from __future__ import annotations

from typing import Any

import pytest

from scripts import start_dev


class _FakeProc:
    def __init__(self) -> None:
        self.pid = 99999
        self._alive = True

    def poll(self) -> int | None:
        return None if self._alive else 0


def test_monitor_processes_hotkey_restart_kills_child_and_returns_sentinel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """运行中按下 r 应终止旧子进程并返回 _RESTART_REQUESTED。"""
    proc = _FakeProc()
    killed: list[int] = []
    monkeypatch.setattr(start_dev, "_poll_console_hotkey", lambda: "restart")
    monkeypatch.setattr(start_dev, "_kill_tree", lambda pid, owned_session=False: killed.append(pid))

    code = start_dev._monitor_processes([("electron", proc)], allow_restart=True)  # type: ignore[list-item]
    assert code == start_dev._RESTART_REQUESTED
    assert killed == [99999]


def test_interactive_main_restarts_on_sentinel_then_quits(monkeypatch: pytest.MonkeyPatch) -> None:
    """无参交互模式收到 _RESTART_REQUESTED 自动重跑，结束后按 q 正常退出 0。"""
    runs: list[str] = []
    results = iter([start_dev._RESTART_REQUESTED, 0])

    monkeypatch.setattr(start_dev.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(start_dev, "_interactive_choice", lambda: "electron")
    monkeypatch.setattr(start_dev, "_post_run_prompt", lambda _mode, _code: "quit")

    def _fake_electron(_args: Any, _tools: Any) -> int:
        runs.append("electron")
        return next(results)

    monkeypatch.setattr(start_dev, "_run_electron", _fake_electron)
    assert start_dev.main([]) == 0
    assert runs == ["electron", "electron"]


def test_explicit_mode_runs_once_without_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    """显式传入模式参数时不进入交互循环，只执行一次。"""
    calls: list[str] = []

    def _fake_check(_tools: Any) -> int:
        calls.append("check")
        return 0

    monkeypatch.setattr(start_dev, "_run_check", _fake_check)
    monkeypatch.setattr(
        start_dev,
        "_post_run_prompt",
        lambda *_args: pytest.fail("显式传参不应触发交互提示"),
    )
    assert start_dev.main(["check"]) == 0
    assert calls == ["check"]
