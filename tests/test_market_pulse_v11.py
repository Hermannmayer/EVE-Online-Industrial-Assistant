"""市场监控 v11 回归测试：FMenu 规范、表格排序、板块表数值格式与 AI 研判系统审计升级。"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from PySide6.QtCore import QObject

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_no_raw_qt_menu_in_market_pulse_qml() -> None:
    """市场监控所有 QML 页面不得使用原生 Menu/MenuItem，必须统一使用 FMenu/FMenuItem。"""
    qml_dir = REPO_ROOT / "ui_qml" / "qml" / "pages" / "market_pulse"
    files = list(qml_dir.glob("*.qml")) + [REPO_ROOT / "ui_qml" / "qml" / "pages" / "MarketPulsePane.qml"]
    import re

    for f in files:
        raw = f.read_text(encoding="utf-8")
        text = re.sub(r"/\*.*?\*/", "", raw, flags=re.S)
        text = re.sub(r"//.*", "", text)
        assert not re.search(r"(?<![A-Za-z0-9_])Menu\s*\{", text), f"Raw Menu found in {f.name}"
        assert not re.search(r"(?<![A-Za-z0-9_])MenuItem\s*\{", text), f"Raw MenuItem found in {f.name}"
        assert "Theme.fs(" not in text, f"Forbidden Theme.fs( in {f.name}"
        assert not re.search(r"(?<![A-Za-z0-9_])Canvas\s*\{", text), f"Forbidden Canvas in {f.name}"


def test_format_catalog_row_compact_price_and_numeric_sort_fields() -> None:
    """_format_catalog_row 使用紧凑现价 + 完整悬停现价 + 数值排序字段，并保留显式 0 成交额。"""
    from ui_qml.bridge.market_pulse_bridge import _format_catalog_row

    row = _format_catalog_row(
        {
            "type_id": 28844,
            "name": "方舟级",
            "price": 6_892_000_000.0,
            "chg_1d": -14.81,
            "chg_7d": 0.09,
            "margin_pct": -5.11,
            "daily_isk": 0.0,
        }
    )
    assert row["priceText"] == "6.89B"
    assert "6,892,000,000" in row["priceFullText"]
    assert row["priceVal"] == 6_892_000_000.0
    assert row["chg1dVal"] == -14.81
    assert row["chg7dVal"] == 0.09
    assert row["marginPctVal"] == -5.11
    assert row["dailyIskVal"] == 0.0


def test_parse_llm_brief_json_grounds_type_id_and_computes_diff_badge() -> None:
    """_parse_llm_brief_json 校验 typeId 真实性、保留结构化字段并计算相对上次研判的变化标签。"""
    from ui_qml.bridge.ai_bridge import _parse_llm_brief_json

    snapshot = {
        "scope": "market",
        "candidates": [
            {
                "type_id": 34,
                "name": "三钛合金",
                "sell_price": 5.0,
                "buy_price": 4.5,
                "chg_7d": 8.5,
                "has_blueprint": False,
            },
            {
                "type_id": 587,
                "name": "裂谷级",
                "sell_price": 650_000.0,
                "buy_price": 590_000.0,
                "chg_7d": -4.2,
                "has_blueprint": True,
            },
        ],
    }
    raw = """
    {
      "summary": ["核心结论 A"],
      "cards": [
        {
          "typeId": 34,
          "name": "三钛合金",
          "direction": "long",
          "horizon": "7d",
          "confidence": 82,
          "riskLevel": "med",
          "buyLine": 4.6,
          "sellLine": 5.8,
          "stopLoss": 4.2,
          "expectedRoiPct": 16.0,
          "thesis": "需求回升"
        },
        {
          "typeId": 99999999,
          "name": "幻觉物品",
          "direction": "long",
          "thesis": "不应通过校验"
        },
        {
          "typeId": 587,
          "name": "裂谷级",
          "direction": "short",
          "horizon": "7d",
          "confidence": 70,
          "riskLevel": "high",
          "thesis": "供给过剩"
        }
      ]
    }
    """
    prev_cards = [{"typeId": 587, "direction": "long"}]
    summary, cards = _parse_llm_brief_json(raw, snapshot=snapshot, prev_cards=prev_cards)
    assert summary == ["核心结论 A"]
    # 幻觉 typeId 99999999 应被归零以防误绑物品跳转
    tids = [c["typeId"] for c in cards]
    assert tids == [34, 0, 587]
    c34, c_halluc, c587 = cards[0], cards[1], cards[2]
    assert c_halluc["hasBlueprint"] is False
    assert c34["direction"] == "long"
    assert c34["hasBlueprint"] is False
    assert c34["diffBadge"] == "新增"
    assert c34["buyLine"] == 4.6
    assert c34["sellLine"] == 5.8
    assert c587["hasBlueprint"] is True
    assert "反转" in c587["diffBadge"]


def test_ai_brief_cancel_and_stale_worker_guard(qtbot) -> None:
    """取消旧研判或旧 worker 延迟到达时，不得污染新研判的 busy/stage 状态。"""
    from ui_qml.bridge.ai_bridge import AiBridge

    bridge = AiBridge.__new__(AiBridge)
    QObject.__init__(bridge)
    bridge._ai_brief_busy = True
    bridge._ai_brief_stage = "正在生成…"
    bridge._ai_brief_error = "旧错误"
    bridge._ai_brief_scope = "market"
    bridge._ai_briefs_by_scope = {"market": {"error": "旧错误", "cards": [], "summary": []}}
    bridge._ai_brief_worker = object()
    bridge._retired_workers = []

    # dismissAiBriefError 同时清理当前和缓存中的 error
    bridge.dismissAiBriefError()
    assert bridge._ai_brief_error == ""
    assert bridge._ai_briefs_by_scope["market"]["error"] == ""

    # 模拟 stale sender 触发 _on_ai_brief_ready 和 _on_ai_brief_cancelled
    stale_worker = object()
    bridge.sender = MagicMock(return_value=stale_worker)
    bridge._on_ai_brief_cancelled()
    assert bridge._ai_brief_busy is True
    assert bridge._ai_brief_stage == "正在生成…"

    bridge._on_ai_brief_ready({"scope": "market", "summary": ["stale"], "cards": []})
    assert bridge._ai_brief_busy is True
    assert bridge._ai_briefs_by_scope["market"]["summary"] == []


def test_persistent_trigger_cooldown_dedup() -> None:
    """_should_fire_persistent_trigger 在 30 分钟冷却期内抑制无显著变化的重复告警。"""
    from services.market_chain_service import _TRIGGER_LAST_FIRED, _should_fire_persistent_trigger

    key = (10000002, "test_cooldown_unit", 0, "up")
    _TRIGGER_LAST_FIRED.pop(key, None)
    try:
        assert _should_fire_persistent_trigger(key, 10.0, 1000.0, min_delta=2.0, cooldown=1800.0) is True
        # 冷却期内微小变化被抑制
        assert _should_fire_persistent_trigger(key, 10.5, 1100.0, min_delta=2.0, cooldown=1800.0) is False
        # 冷却期内显著变化放行
        assert _should_fire_persistent_trigger(key, 13.0, 1200.0, min_delta=2.0, cooldown=1800.0) is True
        # 冷却期满放行
        assert _should_fire_persistent_trigger(key, 13.1, 3100.0, min_delta=2.0, cooldown=1800.0) is True
    finally:
        _TRIGGER_LAST_FIRED.pop(key, None)
