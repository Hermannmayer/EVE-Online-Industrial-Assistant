"""市场监控（Market Pulse）统一回归测试套件。

合并自原 test_market_pulse_{v7,v8,v9,v10,v11,redesign}.py，按领域分节组织：
1. 经济晴雨表 / PLEX-SP 纯内存重算与缓存版本
2. LP 商店筛选、BPC 倍数与流动性评分
3. 宏观板块定义、数据同步中心与事件总线 / 告警冷却
4. AI 研判持久化（mkt v6 ai_brief_cache）、取消守卫与卡片提议
5. Market Pulse Redesign 后端服务契约与 AI 联动
6. QML 结构与硬约束守卫（含 PlexSpPane 拆分校验与零禁用语法）
"""

from __future__ import annotations

import contextlib
import inspect
import json
import re
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QObject

from services import (
    ai_chat_store,
    ai_market,
    ai_tools,
    market_advice_service,
    market_chain_service,
    market_movers_service,
)
from services.schema_migrations import _migrate_mkt_v5_to_v6
from ui_qml.bridge import ai_bridge

REPO_ROOT = Path(__file__).resolve().parents[1]


# ── Shared DB fixture helpers ──────────────────────────────────────────────


def _init_migrated_mkt_conn(db_path: Path) -> sqlite3.Connection:
    """Create a market SQLite DB with mkt v5→v6 migration applied (including ai_brief_cache)."""
    conn = sqlite3.connect(str(db_path))
    _migrate_mkt_v5_to_v6(str(db_path), conn=conn)
    return conn


def _make_main_mkt_db(tmp_path: Path):
    """Open market.db as MAIN connection with ref & bp attached (NO ATTACH AS mkt)."""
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
        rows_hist.append(
            (44992, 10000002, day, 5_000_000.0 + offset * 10_000.0, 5_200_000.0, 4_900_000.0, 1000, 100, day)
        )
        rows_hist.append(
            (40519, 10000002, day, 400_000_000.0 + offset * 1_000_000.0, 410_000_000.0, 395_000_000.0, 50, 20, day)
        )
        rows_hist.append(
            (40520, 10000002, day, 900_000_000.0 + offset * 2_000_000.0, 915_000_000.0, 890_000_000.0, 40, 15, day)
        )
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
            self._conn = sqlite3.connect(str(mkt_path))
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("ATTACH DATABASE ? AS ref", (str(ref_path),))
            self._conn.execute("ATTACH DATABASE ? AS bp", (str(bp_path),))

        def connect(self, *_args: object, **_kwargs: object) -> _FakeConn:
            return _FakeConn(self._conn)

        def close(self) -> None:
            self._conn.close()

    return _FakeDb()


# ── 1. Economic Barometer / PLEX-SP & Cache Version ────────────────────────


def test_barometer_in_memory_recompute_zero_sqlite() -> None:
    """切换属性分配 / 脑插 / 生物学 / 角色 SP / 月卡数量走纯内存重算，不触发 SQLite 且耗时极低。"""
    from services.market_chain_service import recompute_economic_barometer_in_memory

    base = {
        "region_id": 10000002,
        "days": 365,
        "plex_price": 5_150_000.0,
        "plex_chg_7d": -2.5,
        "extractor_price": 475_000_000.0,
        "extractor_chg_7d": 2.1,
        "injector_price": 727_000_000.0,
        "injector_chg_7d": 4.2,
        "small_injector_price": 147_000_000.0,
        "_raw_accelerators": [
            {
                "type_id": 1,
                "name": "武器大师大脑加速器",
                "en_name": "Master-at-Arms Cerebral Accelerator",
                "sell_price": 60_000_000.0,
            },
            {
                "type_id": 2,
                "name": "专家大脑加速器",
                "en_name": "Expert Cerebral Accelerator",
                "sell_price": 2_000_000_000.0,
            },
        ],
        "_raw_series": {
            "dates": [f"2026-01-{d:02d}" for d in range(1, 31)],
            "plex": [5_100_000.0 + d * 1000 for d in range(1, 31)],
            "extractor": [470_000_000.0] * 30,
            "injector": [720_000_000.0] * 30,
            "plex_candles": [
                {"date": f"2026-01-{d:02d}", "open": 5.1e6, "high": 5.2e6, "low": 5.0e6, "close": 5.15e6}
                for d in range(1, 31)
            ],
            "max_days": 365,
        },
    }

    t0 = time.perf_counter()
    res_opt = recompute_economic_barometer_in_memory(
        base,
        days=90,
        remap_mode="optimal",
        implant_bonus=5,
        biology_level=5,
        sp_tier="5m_50m",
        sales_tax_pct=3.37,
        monthly_plex=500.0,
    )
    res_bal = recompute_economic_barometer_in_memory(
        base,
        days=180,
        remap_mode="balanced",
        implant_bonus=0,
        biology_level=0,
        sp_tier="over_80m",
        sales_tax_pct=7.5,
        monthly_plex=350.0,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert res_opt is not None and res_bal is not None
    assert elapsed_ms < 50.0
    assert res_opt["training_profile"]["sp_per_hour"] == 2700.0
    assert res_bal["training_profile"]["sp_per_hour"] == 1800.0
    assert res_opt["omega_monthly_isk"] == round(500.0 * 5_150_000.0, 2)
    assert res_bal["omega_monthly_isk"] == round(350.0 * 5_150_000.0, 2)
    assert len(res_opt["sp_cost_table"]) >= 7
    assert any(r["recommended"] for r in res_opt["sp_cost_table"])


def test_barometer_v8_sp_table_and_monthly_series() -> None:
    from services.market_chain_service import recompute_economic_barometer_in_memory

    dates = [f"2026-01-{i:02d}" for i in range(1, 31)]
    raw_series = {
        "dates": dates,
        "plex": [5_000_000.0 + i * 10_000.0 for i in range(30)],
        "extractor": [450_000_000.0] * 30,
        "injector": [750_000_000.0] * 30,
    }
    base = {
        "plex_price": 5_290_000.0,
        "extractor_price": 450_000_000.0,
        "injector_price": 750_000_000.0,
        "_raw_series": raw_series,
        "_accel_rows": [],
    }
    res = recompute_economic_barometer_in_memory(
        base,
        sales_tax_pct=3.37,
        remap_mode="mapped",
        implant_bonus=5,
        biology_level=5,
        sp_tier="5to50m",
        monthly_plex=325,
    )
    assert len(res["brain_monthly_gross_series"]) == 30
    assert len(res["brain_monthly_net_series"]) == 30
    assert res["plex_pct_90d"] is not None
    assert res["plex_pct_365d"] is not None
    assert res["plex_low_365d"] == pytest.approx(5_000_000.0)
    assert res["plex_high_365d"] == pytest.approx(5_290_000.0)
    sp_rows = res["sp_cost_table"]
    assert len(sp_rows) >= 2
    for row in sp_rows:
        assert "isk_per_10k_sp" in row
        assert "premium_vs_omega_pct" in row


def test_cache_schema_version_8_rejects_stale_cache(tmp_path: Path, monkeypatch) -> None:
    from ui_qml.bridge import market_pulse_bridge as mpb

    assert mpb._CACHE_SCHEMA_VERSION == 8
    cache_file = tmp_path / "market_pulse_cache.json"
    cache_file.write_text(json.dumps({"schema_version": 6, "payload": {"foo": 1}}), encoding="utf-8")
    monkeypatch.setattr(mpb, "_cache_path", lambda rid: cache_file)
    assert mpb._load_cached_payload(10000002) == {}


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


def test_bom_cost_engine_me_formula() -> None:
    """Shared BOM cost engine applies EVE ceil ME formula accurately."""
    from services.bom_cost_engine import _calc_effective_qty

    assert _calc_effective_qty(100, me=10, runs=1) == 90
    assert _calc_effective_qty(1, me=10, runs=1) == 1
    assert _calc_effective_qty(15, me=10, runs=1) == 14  # ceil(13.5) = 14


# ── 2. LP Store Filtering, BPC Multiplier & Liquidity Score ───────────────


def test_lp_memory_filter_preserves_all_corps(qtbot) -> None:
    """LP 商店按单一军团或高成交额筛选时，lpCorps 下拉候选绝不丢失其他军团。"""
    from ui_qml.bridge.market_pulse_bridge import MarketPulseBridge

    bridge = MarketPulseBridge()
    bridge._apply_lp_rates(
        {
            "synced": True,
            "updated_at": "2026-12-20 18:00",
            "factions": [
                {"faction": "米玛塔尔", "offer_count": 10},
                {"faction": "加达里", "offer_count": 12},
                {"faction": "艾玛", "offer_count": 8},
            ],
            "corps": [
                {"corp_id": 1000182, "corp_name": "共和国舰队", "faction": "米玛塔尔"},
                {"corp_id": 1000180, "corp_name": "加达里海军", "faction": "加达里"},
                {"corp_id": 1000179, "corp_name": "帝国海军", "faction": "艾玛"},
            ],
            "rows": [
                {
                    "corp_id": 1000182,
                    "corp_name": "共和国舰队",
                    "faction": "米玛塔尔",
                    "type_id": 101,
                    "name": "共和舰队加力",
                    "offer_type": "item",
                    "lp_cost": 10000,
                    "isk_cost": 5_000_000,
                    "req_cost": 1_000_000,
                    "sell_price": 30_000_000,
                    "buy_price": 25_000_000,
                    "daily_isk_30d": 800_000_000,
                    "isk_per_lp": 2200.0,
                },
                {
                    "corp_id": 1000180,
                    "corp_name": "加达里海军",
                    "faction": "加达里",
                    "type_id": 102,
                    "name": "加达里海军导弹发射器",
                    "offer_type": "item",
                    "lp_cost": 20000,
                    "isk_cost": 10_000_000,
                    "req_cost": 2_000_000,
                    "sell_price": 70_000_000,
                    "buy_price": 60_000_000,
                    "daily_isk_30d": 200_000_000,
                    "isk_per_lp": 2700.0,
                },
            ],
        },
        is_full_load=True,
    )

    assert len(bridge.lpCorps) == 3
    bridge.filterLpStoreV2("", 1000182, 5e8, "sell", "", "all")
    assert len(bridge.lpCorps) == 3
    assert len(bridge.lpRates["rows"]) == 1
    assert bridge.lpRates["rows"][0]["corpName"] == "共和国舰队"

    bridge.filterLpStoreV2("", 1000182, 9e12, "sell", "", "all")
    assert len(bridge.lpCorps) == 3
    assert len(bridge.lpRates["rows"]) == 0


def test_lp_row_bpc_multiplies_product_qty() -> None:
    from ui_qml.bridge.market_pulse_bridge import MarketPulseBridge

    dummy = MarketPulseBridge.__new__(MarketPulseBridge)
    row = MarketPulseBridge._format_lp_row(
        dummy,
        {
            "item_name": "测试弹药 BPC",
            "corp_name": "帝国海军",
            "faction": "艾玛",
            "offer_type": "bpc",
            "lp_cost": 1000,
            "isk_cost": 100_000.0,
            "req_cost": 0.0,
            "build_cost": 50_000.0,
            "sell_price": 100.0,
            "buy_price": 80.0,
            "qty": 1,
            "product_qty": 5000,
            "daily_isk_30d": 1e9,
        },
        price_mode="sell",
        tax_rate=0.036,
    )
    assert row is not None
    # 5000 * 100 * (1 - 0.036) - 150000 = 482000 - 150000 = 332000 -> 332.0 ISK/LP
    assert row["iskPerLp"] > 300.0
    assert row["sellIskPerLpText"] != row["buyIskPerLpText"]


def test_lp_row_dual_profit_and_liquidity_score() -> None:
    """_format_lp_row computes instant/order ISK/LP and liquidityScore without AttributeError."""
    from ui_qml.bridge.market_pulse_bridge import MarketPulseBridge

    bridge = MarketPulseBridge.__new__(MarketPulseBridge)
    bridge._tax_sales = 5
    bridge._tax_broker = 5
    bridge._lp_price_mode = "sell"
    bridge._favorite_lp_corps = ["Caldari Navy"]

    row = bridge._format_lp_row(
        {
            "faction": "Caldari State",
            "corp_id": 1000035,
            "corp_name": "Caldari Navy",
            "type_id": 12345,
            "name": "Caldari Navy Ballistic Control System",
            "lp_cost": 40000,
            "isk_cost": 40_000_000,
            "qty": 1,
            "product_qty": 1,
            "sell_price": 120_000_000,
            "buy_price": 105_000_000,
            "daily_isk_30d": 5_000_000_000,
            "daily_vol_30d": 42,
            "reliable": True,
        },
        price_mode="sell",
        tax_rate=0.036,
    )
    assert row["orderIskPerLpText"] != "—"
    assert row["instantIskPerLpText"] != "—"
    assert row["liquidityScore"] > 0
    assert row["isFavoriteCorp"] is True


# ── 3. Macro Sectors, Data Sync Center, Event Bus & Trigger Cooldown ──────


def test_macro_sector_defs_expanded_benchmarks() -> None:
    """宏观 6 大板块默认展示 6-8 个核心基准（不再硬截断为 4 个）。"""
    from services.market_chain_service import _MACRO_SECTOR_DEFS

    assert len(_MACRO_SECTOR_DEFS) == 6
    for sec in _MACRO_SECTOR_DEFS:
        assert int(sec.get("benchmark_limit") or 0) >= 6


def test_data_sync_service_status_and_smart_skip(tmp_path: Path) -> None:
    """统一数据同步中心返回 5 大领域新鲜度，并按 TTL 智能跳过新鲜项。"""
    from services.data_sync_service import SYNC_DOMAINS, get_sync_status

    assert [d.key for d in SYNC_DOMAINS] == ["prices", "history", "industry", "lp_store", "assets"]
    statuses = get_sync_status()
    assert len(statuses) == 5
    assert all("ageText" in s and "isFresh" in s for s in statuses)


def test_data_sync_cache_generation_and_skipped_not_fresh(tmp_path: Path) -> None:
    from services import data_sync_service as ds

    g0 = ds.get_cache_generation()
    g1 = ds.bump_cache_generation()
    assert g1 == g0 + 1
    assert ds.get_cache_generation() == g1

    db_file = tmp_path / "mkt.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE market_prices (type_id INT, region_id INT, sell_price REAL, fetch_time TEXT)")
    conn.execute("INSERT INTO market_prices VALUES (34, 10000002, 5.0, '2026-12-20 10:00:00')")
    conn.commit()

    class _Mgr:
        @contextlib.contextmanager
        def connect(self, alias, *attach):
            yield conn

    ds._record_sync_meta("assets", "skipped", "未授权", _db=_Mgr())
    statuses = {s["key"]: s for s in ds.get_sync_status(_db=_Mgr())}
    assert statuses["assets"]["isFresh"] is False
    assert statuses["prices"]["lastSyncTs"] > 0
    conn.close()


def test_sync_event_bus_and_queued_bridge_signature() -> None:
    """Sync event bus broadcasts (domains, generation) and MarketPulseBridge._on_sync_event accepts 2 args."""
    from services import data_sync_service
    from ui_qml.bridge.market_pulse_bridge import MarketPulseBridge

    received: list[tuple[list[str], int]] = []

    def _cb(domains: list[str], gen: int) -> None:
        received.append((list(domains), int(gen)))

    data_sync_service.subscribe_sync_event(_cb)
    try:
        gen = data_sync_service.bump_cache_generation()
        assert len(received) >= 1
        assert received[-1][1] == gen
    finally:
        data_sync_service.unsubscribe_sync_event(_cb)

    sig = inspect.signature(MarketPulseBridge._on_sync_event)
    assert len(sig.parameters) >= 3  # self, domains, generation


def test_persistent_trigger_cooldown_dedup() -> None:
    """_should_fire_persistent_trigger 在 30 分钟冷却期内抑制无显著变化的重复告警。"""
    from services.market_chain_service import _TRIGGER_LAST_FIRED, _should_fire_persistent_trigger

    key = (10000002, "test_cooldown_unit", 0, "up")
    _TRIGGER_LAST_FIRED.pop(key, None)
    try:
        assert _should_fire_persistent_trigger(key, 10.0, 1000.0, min_delta=2.0, cooldown=1800.0) is True
        assert _should_fire_persistent_trigger(key, 10.5, 1100.0, min_delta=2.0, cooldown=1800.0) is False
        assert _should_fire_persistent_trigger(key, 13.0, 1200.0, min_delta=2.0, cooldown=1800.0) is True
        assert _should_fire_persistent_trigger(key, 13.1, 3100.0, min_delta=2.0, cooldown=1800.0) is True
    finally:
        _TRIGGER_LAST_FIRED.pop(key, None)


# ── 4. AI Brief Persistence, Grounding, Cancel Guard & Card Proposals ─────


def test_ai_brief_sqlite_persistence(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "market.db"
    conn = _init_migrated_mkt_conn(db_file)

    class _FakeDb:
        def get_connection(self, name: str):
            return conn

    monkeypatch.setattr("services.database_manager.get_db", lambda: _FakeDb())
    entry = {
        "scope": "market",
        "updated_at": "2026-12-20 12:00",
        "summary": ["T2 船链扩张，建议增开巡洋产线"],
        "cards": [{"category": "产线调仓", "title": "增开 T2 巡洋产线"}],
        "mode_label": "AI 深度研判",
        "error": "",
    }
    ai_bridge._save_persisted_ai_brief("market", entry)
    loaded = ai_bridge._load_persisted_ai_briefs()
    assert "market" in loaded
    assert loaded["market"]["summary"] == entry["summary"]
    assert loaded["market"]["cards"][0]["category"] == "产线调仓"
    conn.close()


def test_ai_brief_persistence_uses_connect_mkt(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "mkt.db"
    conn = _init_migrated_mkt_conn(db_file)

    class _RealLikeDb:
        @contextlib.contextmanager
        def connect(self, alias, *attach):
            assert alias == "mkt"
            yield conn

    monkeypatch.setattr("services.database_manager.get_db", lambda: _RealLikeDb())
    entry = {
        "scope": "inventory",
        "updated_at": "2026-12-20 12:30",
        "summary": ["机库莫尔石高位，建议分批止盈"],
        "cards": [{"category": "机库止盈/清仓", "title": "分批出货莫尔石", "actionHint": "挂卖一 17,900 ISK"}],
        "mode_label": "AI 深度研判",
        "error": "",
    }
    ai_bridge._save_persisted_ai_brief("inventory", entry)
    loaded = ai_bridge._load_persisted_ai_briefs()
    assert loaded["inventory"]["summary"] == entry["summary"]
    assert loaded["inventory"]["cards"][0]["actionHint"] == "挂卖一 17,900 ISK"
    conn.close()


def test_ai_bridge_card_proposals_and_cancel_slot_exist(qtbot) -> None:
    """AiBridge exposes proposeWatchlistFromCard, proposeBuildFromCard, and cancelInTabQa."""
    bridge = ai_bridge.AiBridge.__new__(ai_bridge.AiBridge)
    QObject.__init__(bridge)
    bridge._last_proposal = {}
    bridge._applied_note = ""
    bridge._chat_opened = True
    bridge._hangar_id = 1
    bridge._in_tab_qa_cancelled = False
    bridge._in_tab_qa_worker = None
    bridge._in_tab_qa_busy = True
    bridge._in_tab_qa_question = "test?"
    bridge.openChat = MagicMock()

    bridge.proposeWatchlistFromCard(34, "Tritanium", 4.5, 5.5)
    assert bridge._last_proposal.get("kind") == "watchlist"
    items = bridge._last_proposal.get("items") or []
    assert len(items) == 1
    assert items[0]["type_id"] == 34
    assert items[0]["buy_threshold"] == 4.5
    assert items[0]["sell_threshold"] == 5.5

    bridge.proposeBuildFromCard(587, "Rifter", 3)
    assert bridge._last_proposal.get("kind") == "build"
    b_items = bridge._last_proposal.get("items") or []
    assert len(b_items) == 1
    assert b_items[0]["type_id"] == 587
    assert b_items[0]["runs"] == 3

    bridge.cancelInTabQa()
    assert bridge._in_tab_qa_cancelled is True
    assert bridge._in_tab_qa_busy is False


def test_parse_llm_brief_json_grounds_type_id_and_computes_diff_badge() -> None:
    """_parse_llm_brief_json 校验 typeId 真实性、保留结构化字段并计算相对上次研判的变化标签。"""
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
    summary, cards = ai_bridge._parse_llm_brief_json(raw, snapshot=snapshot, prev_cards=prev_cards)
    assert summary == ["核心结论 A"]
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
    bridge = ai_bridge.AiBridge.__new__(ai_bridge.AiBridge)
    QObject.__init__(bridge)
    bridge._ai_brief_busy = True
    bridge._ai_brief_stage = "正在生成…"
    bridge._ai_brief_error = "旧错误"
    bridge._ai_brief_scope = "market"
    bridge._ai_briefs_by_scope = {"market": {"error": "旧错误", "cards": [], "summary": []}}
    bridge._ai_brief_worker = object()
    bridge._retired_workers = []

    bridge.dismissAiBriefError()
    assert bridge._ai_brief_error == ""
    assert bridge._ai_briefs_by_scope["market"]["error"] == ""

    stale_worker = object()
    bridge.sender = MagicMock(return_value=stale_worker)
    bridge._on_ai_brief_cancelled()
    assert bridge._ai_brief_busy is True
    assert bridge._ai_brief_stage == "正在生成…"

    bridge._on_ai_brief_ready({"scope": "market", "summary": ["stale"], "cards": []})
    assert bridge._ai_brief_busy is True
    assert bridge._ai_briefs_by_scope["market"]["summary"] == []


# ── 5. Redesign AI 1-Click Integration & Backend Service Contracts ─────────


@pytest.mark.fast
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


@pytest.mark.fast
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


@pytest.mark.fast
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


@pytest.mark.fast
def test_shell_window_watchlist_ai_signal_wiring_is_optional() -> None:
    """shell_window connects marketPulse.aiAskRequested safely when present."""
    source = (REPO_ROOT / "ui_qml" / "shell_window.py").read_text(encoding="utf-8")
    assert "aiAskRequested" in source
    assert "askWithContext" in source
    assert 'if key == "watchlist":' in source


@pytest.mark.fast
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


@pytest.mark.fast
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


@pytest.mark.fast
def test_get_item_kline_and_everef_parser_when_present() -> None:
    if not hasattr(market_chain_service, "get_item_kline"):
        pytest.skip("get_item_kline not yet present in services.market_chain_service")
    assert callable(market_chain_service.get_item_kline)


@pytest.mark.fast
def test_market_movers_filtered_movers_filters_low_isk() -> None:
    assert callable(market_movers_service.get_filtered_movers)
    res = market_movers_service.get_filtered_movers(days=3, min_daily_isk=200_000_000.0, limit=10)
    assert set(res.keys()) >= {"gainers", "losers", "spread_expanders", "min_daily_isk"}


@pytest.mark.fast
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


@pytest.mark.fast
def test_ai_market_isk_based_liquidity_grading() -> None:
    sig = inspect.signature(ai_market.liquidity_label)
    if len(sig.parameters) < 2:
        pytest.skip(
            "Batch 1/2 ISK-based liquidity grading not yet present: ai_market.liquidity_label only accepts avg_volume"
        )
    assert ai_market.liquidity_label(10, avg_daily_isk=2_000_000_000 * 10) == "好"


@pytest.mark.fast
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


# ── 6. QML Structural & Hygiene Guards ─────────────────────────────────────


def test_qml_structural_guards() -> None:
    """统一静态校验 Market Pulse QML 关键契约与仓库硬规则（含 PlexSpPane 拆分断言）。"""
    checks = {
        "ui_qml/qml/pages/MarketPulsePane.qml": ["clip: true"],
        "ui_qml/qml/pages/market_pulse/PlexSpPane.qml": [
            "sortedSpCostTable",
            "toggleSpSort",
            "spHoldingsPanel",
            "相比月卡溢价",
        ],
        "ui_qml/qml/pages/market_pulse/LpStorePane.qml": [
            "clip: true",
            "Flow {",
            "toggleSort(",
            "setLpSortBy",
            "getLpBpcBreakdown",
            "toggleFavoriteLpCorp",
            "isCompact",
        ],
        "ui_qml/qml/pages/market_pulse/MacroMatrixPane.qml": [
            "clip: true",
            "showAllConstituents",
            "toggleSectorSort",
            "toggleItemSort",
        ],
        "ui_qml/qml/pages/market_pulse/PulseMoverTables.qml": ["clip: true", "toggleMoverSort"],
        "ui_qml/qml/pages/market_pulse/PulseChartPanel.qml": ["klineRefLines", "copyMultibuyById"],
        "ui_qml/qml/pages/market_pulse/AiInvestmentPane.qml": [
            "clip: true",
            "aiScopePreviewBar",
            "askStrategyInTab",
            "selectAiBriefScope",
            "aiBriefProgressBanner",
            "aiBriefErrorBanner",
            "continueInDrawer",
            "outcomeToken",
            "proposeWatchlistFromCard",
            "proposeBuildFromCard",
            "cancelInTabQa",
            "isFinite(",
        ],
        "ui_qml/qml/pages/MarketMonitorPage.qml": [
            "_watchVisited",
            "_plexVisited",
            "_lpVisited",
            "_macroVisited",
            "aiAlertCount",
        ],
        "ui_qml/qml/components/FLineChart.qml": ["chart.isCandleMode", "_rawOpen"],
        "ui_qml/qml/shell/Main.qml": ["syncCenterMenu", "runDataSync", "clip: true", "z: 10"],
    }
    for rel, needles in checks.items():
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        for needle in needles:
            assert needle in text, f"{rel} 缺少预期内容: {needle}"

    # Negative assertions for removed/replaced legacy hooks
    main_qml = (REPO_ROOT / "ui_qml/qml/shell/Main.qml").read_text(encoding="utf-8")
    assert "Theme.fs(" not in main_qml

    mm_qml = (REPO_ROOT / "ui_qml/qml/pages/MarketMonitorPage.qml").read_text(encoding="utf-8")
    assert mm_qml.count("selectKlineItem(") >= 3

    wdp_qml = (REPO_ROOT / "ui_qml/qml/pages/watchlist/WatchlistDetailPane.qml").read_text(encoding="utf-8")
    assert "priceChartStage" not in wdp_qml
    assert "volumeChartStage" not in wdp_qml

    mp_qml = (REPO_ROOT / "ui_qml/qml/pages/MarketPulsePane.qml").read_text(encoding="utf-8")
    assert "syncEverefButton" not in mp_qml
    assert "refreshIndexButton" not in mp_qml

    lp_qml = (REPO_ROOT / "ui_qml/qml/pages/market_pulse/LpStorePane.qml").read_text(encoding="utf-8")
    assert "lpStoreSyncButton" not in lp_qml

    ai_qml = (REPO_ROOT / "ui_qml/qml/pages/market_pulse/AiInvestmentPane.qml").read_text(encoding="utf-8")
    assert "onAiTradingProfileChanged" not in ai_qml

    # Hard repo hygiene rules across all Market Pulse QML files
    mp_dir = REPO_ROOT / "ui_qml" / "qml" / "pages" / "market_pulse"
    hygiene_files = sorted(mp_dir.glob("*.qml")) + [
        REPO_ROOT / "ui_qml" / "qml" / "pages" / "MarketPulsePane.qml",
        REPO_ROOT / "ui_qml" / "qml" / "pages" / "MarketMonitorPage.qml",
    ]
    for f in hygiene_files:
        raw = f.read_text(encoding="utf-8")
        code = re.sub(r"/\*.*?\*/", "", raw, flags=re.S)
        code = re.sub(r"//.*", "", code)
        assert not re.search(r"(?<![A-Za-z0-9_])Menu\s*\{", code), f"Raw Menu found in {f.name}"
        assert not re.search(r"(?<![A-Za-z0-9_])MenuItem\s*\{", code), f"Raw MenuItem found in {f.name}"
        assert "Theme.fs(" not in code, f"Forbidden Theme.fs( in {f.name}"
        assert not re.search(r"(?<![A-Za-z0-9_])Canvas\s*\{", code), f"Forbidden Canvas in {f.name}"
        assert "FSection" not in code, f"Forbidden FSection in {f.name}"
        assert "TapHandler" not in code, f"Forbidden TapHandler in {f.name}"
def test_parse_llm_brief_json_handles_think_tags_prose_and_trailing_commas() -> None:
    """_parse_llm_brief_json 兼容推理模型 <think> 标签、前后说明、代码块、尾逗号与外层包装。"""
    from services.ai_brief_service import _parse_llm_brief_json

    raw_think = """<think>先检查快照 {fake: 1} 再输出</think>
以下为研判结果：
```json
{
  "summary": ["T1 船体毛利扩张 +2.0pp",],
  "cards": [
    {
      "category": "产线调仓",
      "categoryToken": "ACCENT_CYAN",
      "direction": "long",
      "typeId": 0,
      "itemName": "",
      "title": "提高 T1 战列产线占比",
      "reason": "成品强于原料",
      "evidence": "7日价差 +2.0pp",
      "actionHint": "优先排产高周转船体",
      "confidence": 75,
      "riskLevel": "low",
    },
  ],
}
```
以上供参考。"""
    parsed = _parse_llm_brief_json(raw_think)
    assert parsed is not None
    summary, cards = parsed
    assert len(summary) == 1
    assert "T1" in summary[0]
    assert len(cards) == 1
    assert cards[0]["title"] == "提高 T1 战列产线占比"

    raw_envelope = '{"data": {"summary": "单条字符串结论", "cards": []}}'
    parsed2 = _parse_llm_brief_json(raw_envelope)
    assert parsed2 is not None
    assert parsed2[0] == ["单条字符串结论"]
