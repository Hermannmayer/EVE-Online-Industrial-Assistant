"""稳定性与后台日志降噪回归测试。"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent


def test_char_config_missing_logs_debug_not_info(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """回归：角色配置文件不存在属于常态，不得在 INFO 级别刷屏。"""
    from services.esi.char_config_validator import load_char_config

    missing = tmp_path / "no_such_char.json"
    with caplog.at_level(logging.DEBUG, logger="eve-assistant"):
        cfg = load_char_config(str(missing))
    assert isinstance(cfg, dict)
    info_msgs = [
        r.getMessage() for r in caplog.records if r.levelno >= logging.INFO and "配置文件不存在" in r.getMessage()
    ]
    debug_msgs = [
        r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG and "配置文件不存在" in r.getMessage()
    ]
    assert not info_msgs
    assert debug_msgs


def test_getprices_empty_history_logged_at_debug_not_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """回归：市场历史单条为空/404 降级为 debug，汇总行上报跳过总数。"""
    import asyncio
    from types import SimpleNamespace

    from services.importers import getprices

    async def _fake_pending(_rids, _tids, _cutoff):
        return [(10000002, 34, None)]

    async def _fake_fetch(_client, _rid: int, _tid: int, _etag: str | None):
        return ([], None)

    async def _fake_save(_entries, _cutoff):
        return 0

    async def _fake_touch(_touched, _fetched_at):
        return 0

    class _DummyClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return None

    fake_bp_repo = SimpleNamespace(get_all_product_ids=lambda _act: [34] if _act == "manufacturing" else [])
    fake_container = SimpleNamespace(blueprint_repo=fake_bp_repo)

    monkeypatch.setattr(getprices, "get_container", lambda: fake_container)
    monkeypatch.setattr(getprices, "_material_type_ids", lambda: set())
    monkeypatch.setattr(getprices, "_pending_history_tasks", _fake_pending)
    monkeypatch.setattr(getprices, "APIClient", _DummyClient)
    monkeypatch.setattr(getprices, "_fetch_history_with_limit", _fake_fetch)
    monkeypatch.setattr(getprices, "_save_histories", _fake_save)
    monkeypatch.setattr(getprices, "_touch_histories", _fake_touch)

    with caplog.at_level(logging.DEBUG, logger="eve-assistant"):
        asyncio.run(getprices.fetch_and_save_histories([("Jita", 10000002)], use_everef=False, full_scan=True))

    warn_msgs = [
        r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING and "市场历史为空/404" in r.getMessage()
    ]
    debug_msgs = [
        r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG and "市场历史为空/404" in r.getMessage()
    ]
    summary_msgs = [
        r.getMessage() for r in caplog.records if r.levelno == logging.INFO and "空/404 跳过 2 条" in r.getMessage()
    ]
    assert not warn_msgs
    assert debug_msgs
    assert summary_msgs
