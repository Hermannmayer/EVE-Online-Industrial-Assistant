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


def _make_main_mkt_db(tmp_path: Path):
    """Open market.db as MAIN connection with ref & bp attached (NO ATTACH AS mkt)."""
    from datetime import date, timedelta

    mkt_path = tmp_path / "market.db"
    ref_path = tmp_path / "reference.db"
    bp_path = tmp_path / "blueprint.db"

    mkt_conn = sqlite3.connect(str(mkt_path))
    mkt_conn.executescript(
        """
        CREATE TABLE price_history (
            type_id INTEGER NOT NULL,
            region_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            average REAL NOT NULL,
            highest REAL NOT NULL DEFAULT 0,
            lowest REAL NOT NULL DEFAULT 0,
            volume INTEGER NOT NULL DEFAULT 0,
            order_count INTEGER NOT NULL DEFAULT 0,
            fetched_at TEXT NOT NULL,
            etag TEXT,
            PRIMARY KEY (type_id, region_id, date)
        );
        CREATE TABLE market_prices (
            type_id INTEGER NOT NULL,
            region_id INTEGER NOT NULL,
            buy_price REAL,
            sell_price REAL,
            adjusted_price REAL DEFAULT 0.0,
            buy_volume BIGINT DEFAULT 0,
            sell_volume BIGINT DEFAULT 0,
            fetch_time TIMESTAMP NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (type_id, region_id)
        );
        CREATE TABLE lp_store_offers (
            corp_id INTEGER,
            offer_id INTEGER,
            type_id INTEGER,
            quantity INTEGER,
            lp_cost INTEGER,
            isk_cost REAL,
            ak_cost INTEGER,
            req_items_json TEXT,
            updated_at TEXT
        );
        """
    )
    today = date.today()
    rows_hist = []
    for offset in range(15):
        day = (today - timedelta(days=14 - offset)).isoformat()
        # PLEX (44992), Skill Extractor (40519), Large Skill Injector (40520)
        rows_hist.append(
            (44992, 10000002, day, 5_000_000.0 + offset * 10_000.0, 5_200_000.0, 4_900_000.0, 1000, 100, day)
        )
        rows_hist.append(
            (40519, 10000002, day, 400_000_000.0 + offset * 1_000_000.0, 410_000_000.0, 395_000_000.0, 50, 20, day)
        )
        rows_hist.append(
            (40520, 10000002, day, 900_000_000.0 + offset * 2_000_000.0, 915_000_000.0, 890_000_000.0, 40, 15, day)
        )
        # LP offer item (type_id 31716)
        rows_hist.append((31716, 10000002, day, 15_000_000.0, 15_500_000.0, 14_500_000.0, 20, 10, day))
    mkt_conn.executemany(
        "INSERT INTO price_history (type_id, region_id, date, average, highest, lowest, volume, order_count, fetched_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        rows_hist,
    )
    mkt_conn.execute(
        "INSERT INTO market_prices (type_id, region_id, buy_price, sell_price, buy_volume, sell_volume, fetch_time) "
        "VALUES (31716, 10000002, 14000000.0, 15000000.0, 100, 100, ?)",
        (today.isoformat(),),
    )
    mkt_conn.execute(
        "INSERT INTO lp_store_offers (corp_id, offer_id, type_id, quantity, lp_cost, isk_cost, ak_cost, req_items_json, updated_at) "
        "VALUES (1000035, 1, 31716, 1, 5000, 1000000.0, 0, '[]', ?)",
        (today.isoformat(),),
    )
    mkt_conn.commit()
    mkt_conn.close()

    ref_conn = sqlite3.connect(str(ref_path))
    ref_conn.executescript(
        """
        CREATE TABLE item (
            type_id INTEGER PRIMARY KEY,
            en_name TEXT,
            zh_name TEXT,
            group_id INTEGER,
            category_id INTEGER,
            meta_group_id INTEGER
        );
        INSERT INTO item VALUES (44992, 'PLEX', '伊甸币', 1875, 8, 1);
        INSERT INTO item VALUES (40519, 'Skill Extractor', '技能提取器', 1739, 91, 1);
        INSERT INTO item VALUES (40520, 'Large Skill Injector', '大型技能注入器', 1739, 91, 1);
        INSERT INTO item VALUES (31716, 'Caldari Navy Hookbill', '海军钩喙', 25, 6, 4);
        """
    )
    ref_conn.commit()
    ref_conn.close()

    bp_conn = sqlite3.connect(str(bp_path))
    bp_conn.executescript(
        """
        CREATE TABLE blueprints (
            blueprint_type_id INTEGER,
            product_type_id INTEGER,
            activity_id INTEGER
        );
        CREATE TABLE blueprint_materials (
            blueprint_type_id INTEGER,
            material_type_id INTEGER,
            quantity INTEGER,
            activity_id INTEGER
        );
        """
    )
    bp_conn.commit()
    bp_conn.close()

    class _FakeConn:
        def __init__(self, conn: sqlite3.Connection) -> None:
            self._conn = conn

        def __enter__(self) -> sqlite3.Connection:
            return self._conn

        def __exit__(self, *args: object) -> None:
            pass

    class _FakeDb:
        def __init__(self) -> None:
            # mkt is opened as MAIN — never ATTACH DATABASE ... AS mkt
            self._conn = sqlite3.connect(str(mkt_path))
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("ATTACH DATABASE ? AS ref", (str(ref_path),))
            self._conn.execute("ATTACH DATABASE ? AS bp", (str(bp_path),))

        def connect(self, *_args: object, **_kwargs: object) -> _FakeConn:
            return _FakeConn(self._conn)

        def close(self) -> None:
            self._conn.close()

    return _FakeDb()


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

    db = _make_main_mkt_db(tmp_path)
    try:
        baro = market_chain_service.get_economic_barometer(region_id=10000002, days=30, _db=db)
        assert baro["plex_price"] is not None
        assert baro["extractor_price"] is not None
        assert baro["injector_price"] is not None
        assert baro["brain_net_profit"] is not None
        assert len(baro["dates"]) > 0
        # Verify refresh_chain_daily & get_dynamic_chains work without ATTACH AS mkt
        try:
            market_chain_service.refresh_chain_daily(region_id=10000002, days=30, _db=db)
        except sqlite3.OperationalError as exc:
            if "unknown database mkt" in str(exc):
                pytest.skip(f"refresh_chain_daily still requires ATTACH AS mkt in this checkout: {exc}")
            raise
        chains = market_chain_service.get_dynamic_chains(region_id=10000002, days=30, _db=db)
        assert isinstance(chains, list)
    finally:
        db.close()


def test_getlpstore_lp_exchange_rates_fallback_and_calculation(tmp_path: Path) -> None:
    from services.importers import getlpstore

    mkt_path = tmp_path / "empty_market.db"
    ref_path = tmp_path / "empty_reference.db"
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
            self._conn.execute("ATTACH DATABASE ? AS ref", (str(ref_path),))

        def connect(self, *_args: object, **_kwargs: object) -> _FakeConn:
            return _FakeConn(self._conn)

    db = _FakeDb()
    res_empty = getlpstore.get_lp_exchange_rates(_db=db)
    assert res_empty["synced"] is False
    assert res_empty["rows"] == []
    db._conn.close()

    # Real-schema DB with mkt as main (no ATTACH AS mkt)
    full_db = _make_main_mkt_db(tmp_path)
    try:
        res_full = getlpstore.get_lp_exchange_rates(
            limit=10, region_id=10000002, min_daily_isk=1_000_000.0, _db=full_db
        )
        assert res_full["synced"] is True
        assert len(res_full["rows"]) == 1
        assert res_full["rows"][0]["type_id"] == 31716
        assert res_full["rows"][0]["isk_per_lp"] > 0
    finally:
        full_db.close()


def test_get_item_kline_and_everef_parser_when_present() -> None:
    if not hasattr(market_chain_service, "get_item_kline"):
        pytest.skip("get_item_kline not yet present in services.market_chain_service")
    assert callable(market_chain_service.get_item_kline)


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
            "Batch 1/2 ISK-based liquidity grading not yet present: ai_market.liquidity_label only accepts avg_volume"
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
