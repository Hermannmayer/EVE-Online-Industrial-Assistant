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


def test_getprices_empty_history_logged_at_debug_not_warning() -> None:
    """回归：市场历史单条为空/404 降级为 debug，汇总行上报跳过总数。"""
    src = (_ROOT / "services" / "importers" / "getprices.py").read_text(encoding="utf-8")
    assert 'log.warning("市场历史为空/404' not in src
    assert 'log.debug("市场历史为空/404，跳过 type=%s region=%s", tid, rid)' in src
    assert "空/404 跳过 %s 条" in src
