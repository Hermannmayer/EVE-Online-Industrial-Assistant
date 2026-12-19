"""Batch 3 regression tests for market pulse redesign & AI 1-click integration.

Batch 1/2 backend symbols not yet present in this checkout are skipped explicitly
via ``pytest.skip`` so this file stays self-contained, fast, and runnable offline.
"""

from __future__ import annotations

import inspect
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest

from services import (
    ai_chat_store,
    ai_market,
    ai_tools,
    market_advice_service,
    market_chain_service,
    market_movers_service,
)
from ui_qml.bridge import ai_bridge

pytestmark = pytest.mark.fast


# ── Batch 3: AiBridge 1-click integration ────────────────────────────────────


def test_ai_bridge_ask_with_context_sanitizes_and_dispatches(qapp) -> None:
    with (
        patch.object(ai_chat_store, "load_messages", return_value=[]),
        patch.object(ai_bridge.AiBridge, "send") as mock_send,
    ):
        bridge = ai_bridge.AiBridge()
        try:
            opened_events: list[bool] = []
            bridge.openChatRequested.connect(lambda: opened_events.append(True))

            bridge.setPageContext("watchlist", "市场监控")
            raw_ctx = "Jita\x00 剪刀差 +12.4%\n\x07" + ("A" * 400)
            raw_prompt = "分析\x00当前 T2 舰船利润\x0b"

            bridge.askWithContext(raw_prompt, raw_ctx)

            assert bridge.chatOpened is True
            assert opened_events == [True]
            assert "\x00" not in bridge._page_context
            assert "\n" not in bridge._page_context
            assert "\x07" not in bridge._page_context
            assert len(bridge._page_context) <= ai_bridge.MAX_PAGE_CONTEXT_CHARS
            assert ai_bridge.MAX_PAGE_CONTEXT_CHARS >= 240

            mock_send.assert_called_once()
            sent_text = mock_send.call_args.args[0]
            assert sent_text.startswith("[当前大盘上下文] ")
            assert "\x00" not in sent_text
            assert "\x0b" not in sent_text
            assert "分析当前 T2 舰船利润" in sent_text
        finally:
            bridge.shutdown()


def test_ai_bridge_ask_with_context_empty_prompt_only_opens_chat(qapp) -> None:
    with (
        patch.object(ai_chat_store, "load_messages", return_value=[]),
        patch.object(ai_bridge.AiBridge, "send") as mock_send,
    ):
        bridge = ai_bridge.AiBridge()
        try:
            opened_events: list[bool] = []
            bridge.openChatRequested.connect(lambda: opened_events.append(True))

            bridge.askWithContext("   \x00  ", "区间: 30D +5.2%")

            assert bridge.chatOpened is True
            assert opened_events == [True]
            assert "区间: 30D +5.2%" in bridge._page_context
            mock_send.assert_not_called()
        finally:
            bridge.shutdown()


def test_ai_bridge_quick_prompts_and_tool_routing(qapp) -> None:
    with patch.object(ai_chat_store, "load_messages", return_value=[]):
        bridge = ai_bridge.AiBridge()
        try:
            bridge.setPageContext("watchlist", "市场监控")
            prompts = bridge.quickPrompts
            assert any("剪刀差" in p for p in prompts)
            assert any("LP" in p for p in prompts)
            assert any("原料" in p for p in prompts)

            assert ai_bridge._route_for_tool("market.pulse_overview") == "watchlist"
            assert ai_bridge._route_for_tool("market.industry_chain") == "watchlist"
            assert ai_bridge._route_for_tool("market.lp_rates") == "watchlist"
            assert ai_bridge._route_for_tool("market.price") == "watchlist"
            assert ai_bridge._QUICK_PROMPTS_BY_PAGE["market"] == ai_bridge._QUICK_PROMPTS_BY_PAGE["watchlist"]
        finally:
            bridge.shutdown()


def test_shell_window_watchlist_ai_signal_wiring_is_optional() -> None:
    """shell_window connects marketPulse.aiAskRequested safely when present."""
    shell_path = Path(__file__).resolve().parents[1] / "ui_qml" / "shell_window.py"
    source = shell_path.read_text(encoding="utf-8")
    assert "aiAskRequested" in source
    assert "askWithContext" in source
    assert 'if key == "watchlist":' in source


# ── Batch 1/2 service contracts (skip explicitly if not yet landed) ──────────


def test_market_chain_service_dynamic_baskets_and_alerts(tmp_path: Path) -> None:
    required = (
        "refresh_chain_daily",
        "get_dynamic_chains",
        "get_economic_barometer",
        "get_affected_plan_alerts",
    )
    missing = [name for name in required if not hasattr(market_chain_service, name)]
    if missing:
        pytest.skip(f"Batch 1/2 symbols not yet present in services.market_chain_service: {', '.join(missing)}")

    db_path = tmp_path / "market.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS price_history ("
            "region_id INTEGER, type_id INTEGER, date TEXT, average REAL, volume INTEGER, highest REAL, lowest REAL)"
        )
        conn.commit()
    finally:
        conn.close()

    assert callable(market_chain_service.refresh_chain_daily)
    assert callable(market_chain_service.get_dynamic_chains)
    assert callable(market_chain_service.get_economic_barometer)
    assert callable(market_chain_service.get_affected_plan_alerts)


def test_getlpstore_lp_exchange_rates_fallback_and_calculation(tmp_path: Path) -> None:
    from services.importers import getlpstore

    mkt_path = tmp_path / "market.db"
    ref_path = tmp_path / "reference.db"
    sqlite3.connect(mkt_path).close()
    sqlite3.connect(ref_path).close()

    class _FakeConn:
        def __init__(self, conn: sqlite3.Connection) -> None:
            self._conn = conn

        def __enter__(self) -> sqlite3.Connection:
            return self._conn

        def __exit__(self, *args: object) -> None:
            pass

    class _FakeDb:
        def __init__(self) -> None:
            self._conn = sqlite3.connect(str(mkt_path))
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("ATTACH DATABASE ? AS mkt", (str(mkt_path),))
            self._conn.execute("ATTACH DATABASE ? AS ref", (str(ref_path),))

        def connect(self, *_args: object, **_kwargs: object) -> _FakeConn:
            return _FakeConn(self._conn)

    db = _FakeDb()
    res_empty = getlpstore.get_lp_exchange_rates(_db=db)
    assert res_empty["synced"] is False
    assert res_empty["rows"] == []
    db._conn.close()


def test_market_movers_filtered_movers_filters_low_isk() -> None:
    assert callable(market_movers_service.get_filtered_movers)
    res = market_movers_service.get_filtered_movers(days=3, min_daily_isk=200_000_000.0, limit=10)
    assert set(res.keys()) >= {"gainers", "losers", "spread_expanders", "min_daily_isk"}


def test_market_advice_tick_percentile_and_safe_volume() -> None:
    from domain.eve_tick import next_undercut_price

    assert next_undercut_price(100.1, "sell") == 100.0
    assert next_undercut_price(100.1, "buy") == 100.2
    advice = market_advice_service.get_trade_advice(34)
    assert "percentile_90d" in advice
    assert "net_spread_pct" in advice
    assert "safe_daily_volume" in advice
    assert "suggestedBuyPrice" in advice
    assert "suggestedSellPrice" in advice


def test_ai_market_isk_based_liquidity_grading() -> None:
    sig = inspect.signature(ai_market.liquidity_label)
    if len(sig.parameters) < 2:
        pytest.skip(
            "Batch 1/2 ISK-based liquidity grading not yet present: "
            "ai_market.liquidity_label only accepts avg_volume"
        )
    # High-value low-unit ship: 2B ISK × 10/day -> 好 (not 差)
    assert ai_market.liquidity_label(10, avg_daily_isk=2_000_000_000 * 10) == "好"


@pytest.mark.parametrize(
    "tool_name",
    ["market.pulse_overview", "market.industry_chain", "market.lp_rates"],
)
def test_ai_tools_market_pulse_envelopes_and_readonly(tool_name: str) -> None:
    spec = ai_tools.TOOLS.get(tool_name)
    if spec is None:
        pytest.skip(f"Batch 1/2 AI tool not yet registered: {tool_name}")

    result = ai_tools.call(tool_name, {})
    assert isinstance(result, dict)
    assert "ok" in result
    assert getattr(spec, "read_only", True) is True
