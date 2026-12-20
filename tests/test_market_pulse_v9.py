"""市场监控 v9（全模块深度审计 P0/P1 修复与交叉对抗加固）单元测试。"""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path


def test_data_sync_cache_generation_and_skipped_not_fresh(tmp_path):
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

    # Record a skipped domain and verify get_sync_status does NOT mark it fresh
    ds._record_sync_meta("assets", "skipped", "未授权", _db=_Mgr())
    statuses = {s["key"]: s for s in ds.get_sync_status(_db=_Mgr())}
    assert statuses["assets"]["isFresh"] is False
    assert statuses["prices"]["lastSyncTs"] > 0
    conn.close()


def test_ai_brief_persistence_uses_connect_mkt(tmp_path, monkeypatch):
    from ui_qml.bridge import ai_bridge as ab

    db_file = tmp_path / "mkt.db"
    conn = sqlite3.connect(str(db_file))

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
    ab._save_persisted_ai_brief("inventory", entry)
    loaded = ab._load_persisted_ai_briefs()
    assert loaded["inventory"]["summary"] == entry["summary"]
    assert loaded["inventory"]["cards"][0]["actionHint"] == "挂卖一 17,900 ISK"
    conn.close()


def test_lp_row_bpc_multiplies_product_qty():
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


def test_v9_qml_structural_invariants():
    root = Path(__file__).resolve().parents[1]
    main_qml = (root / "ui_qml/qml/shell/Main.qml").read_text(encoding="utf-8")
    assert "Theme.fs(" not in main_qml

    mm_qml = (root / "ui_qml/qml/pages/MarketMonitorPage.qml").read_text(encoding="utf-8")
    assert mm_qml.count("selectKlineItem(") >= 3

    ai_qml = (root / "ui_qml/qml/pages/market_pulse/AiInvestmentPane.qml").read_text(encoding="utf-8")
    assert "aiBriefErrorBanner" in ai_qml
    assert "continueInDrawer" in ai_qml
    assert "onAiTradingProfileChanged" not in ai_qml
    assert "outcomeToken" in ai_qml

    fl_qml = (root / "ui_qml/qml/components/FLineChart.qml").read_text(encoding="utf-8")
    assert "chart.isCandleMode" in fl_qml
    assert "_rawOpen" in fl_qml
