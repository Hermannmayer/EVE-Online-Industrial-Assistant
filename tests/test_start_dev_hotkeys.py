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


def test_interactive_fresh_flag_not_clobbered_by_menu_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """--fresh 进入交互菜单选 electron 时，不得篡改 args.fresh 且运行参数必须保留 fresh=True。"""
    seen_fresh: list[bool] = []

    monkeypatch.setattr(start_dev.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(start_dev, "_interactive_choice", lambda: "electron")
    monkeypatch.setattr(start_dev, "_post_run_prompt", lambda _mode, _code: "quit")

    def _record_fresh(run_args: Any, _tools: Any) -> int:
        seen_fresh.append(bool(run_args.fresh))
        return 0

    monkeypatch.setattr(start_dev, "_run_electron", _record_fresh)

    assert start_dev.main(["--fresh"]) == 0
    assert seen_fresh == [True]

    # 未传 --fresh 时先选 fresh 再返回菜单选 electron，不应互相污染
    seen_seq: list[bool] = []
    choices = iter(["fresh", "electron"])
    prompts = iter(["menu", "quit"])
    monkeypatch.setattr(start_dev, "_interactive_choice", lambda: next(choices))
    monkeypatch.setattr(start_dev, "_post_run_prompt", lambda _mode, _code: next(prompts))

    def _record_seq(run_args: Any, _tools: Any) -> int:
        seen_seq.append(bool(run_args.fresh))
        return 0

    monkeypatch.setattr(start_dev, "_run_electron", _record_seq)

    assert start_dev.main([]) == 0
    assert seen_seq == [True, False]


def test_print_banner_hotkey_hint_only_on_windows_tty(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """仅在 IS_WINDOWS and sys.stdin.isatty() 为真时显示 [r] 热重启提示。"""
    monkeypatch.setattr(start_dev, "IS_WINDOWS", False)
    monkeypatch.setattr(start_dev.sys.stdin, "isatty", lambda: True)
    start_dev._print_banner("Web", "root", [], allow_restart=True)
    assert "[r]" not in capsys.readouterr().out

    monkeypatch.setattr(start_dev, "IS_WINDOWS", True)
    monkeypatch.setattr(start_dev.sys.stdin, "isatty", lambda: False)
    start_dev._print_banner("Web", "root", [], allow_restart=True)
    assert "[r]" not in capsys.readouterr().out

    monkeypatch.setattr(start_dev.sys.stdin, "isatty", lambda: True)
    start_dev._print_banner("Web", "root", [], allow_restart=True)
    assert "[r]" in capsys.readouterr().out


def test_restart_waits_for_ports_released_before_reentry(monkeypatch: pytest.MonkeyPatch) -> None:
    """热重启返回 _RESTART_REQUESTED 后应轮询等待对应模式端口释放再重入。"""
    waited_ports: list[list[int]] = []
    results = iter([start_dev._RESTART_REQUESTED, 0])

    monkeypatch.setattr(start_dev.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(start_dev, "_interactive_choice", lambda: "web")
    monkeypatch.setattr(start_dev, "_post_run_prompt", lambda _mode, _code: "quit")
    monkeypatch.setattr(start_dev, "_run_web", lambda _args, _tools: next(results))

    def _fake_wait_ports(ports: list[int], timeout_s: float = 2.0) -> bool:
        _ = timeout_s
        waited_ports.append(list(ports))
        return True

    monkeypatch.setattr(start_dev, "_wait_ports_released", _fake_wait_ports)

    assert start_dev.main([]) == 0
    assert waited_ports == [[start_dev.DEFAULT_API_PORT, start_dev.DEFAULT_WEB_PORT]]
