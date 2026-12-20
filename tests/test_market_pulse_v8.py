"""市场大盘 v8（性能优化 + 统一同步中心 + 关注页/PLEX-SP/AI 投研重构）单元测试。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest


def test_barometer_v8_sp_table_and_monthly_series():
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


def test_cache_schema_version_8_rejects_stale_cache(tmp_path, monkeypatch):
    from ui_qml.bridge import market_pulse_bridge as mpb

    assert mpb._CACHE_SCHEMA_VERSION == 8
    cache_file = tmp_path / "market_pulse_cache.json"
    cache_file.write_text(json.dumps({"schema_version": 6, "payload": {"foo": 1}}), encoding="utf-8")
    monkeypatch.setattr(mpb, "_cache_path", lambda rid: cache_file)
    assert mpb._load_cached_payload(10000002) == {}


def test_ai_brief_sqlite_persistence(tmp_path, monkeypatch):
    from ui_qml.bridge import ai_bridge as ab

    db_file = tmp_path / "market.db"
    conn = sqlite3.connect(str(db_file))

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
    ab._save_persisted_ai_brief("market", entry)
    loaded = ab._load_persisted_ai_briefs()
    assert "market" in loaded
    assert loaded["market"]["summary"] == entry["summary"]
    assert loaded["market"]["cards"][0]["category"] == "产线调仓"
    conn.close()


def test_v8_qml_structural_guards():
    root = Path(__file__).resolve().parents[1]
    main_qml = (root / "ui_qml/qml/shell/Main.qml").read_text(encoding="utf-8")
    assert "clip: true" in main_qml
    assert "z: 10" in main_qml

    mm_qml = (root / "ui_qml/qml/pages/MarketMonitorPage.qml").read_text(encoding="utf-8")
    assert "_watchVisited" in mm_qml
    assert "_plexVisited" in mm_qml
    assert "_lpVisited" in mm_qml
    assert "_macroVisited" in mm_qml

    wdp_qml = (root / "ui_qml/qml/pages/watchlist/WatchlistDetailPane.qml").read_text(encoding="utf-8")
    assert "priceChartStage" not in wdp_qml
    assert "volumeChartStage" not in wdp_qml

    mp_qml = (root / "ui_qml/qml/pages/MarketPulsePane.qml").read_text(encoding="utf-8")
    assert "syncEverefButton" not in mp_qml
    assert "refreshIndexButton" not in mp_qml
    assert "spHoldingsPanel" in mp_qml
    assert "相比月卡溢价" in mp_qml

    lp_qml = (root / "ui_qml/qml/pages/market_pulse/LpStorePane.qml").read_text(encoding="utf-8")
    assert "lpStoreSyncButton" not in lp_qml

    ai_qml = (root / "ui_qml/qml/pages/market_pulse/AiInvestmentPane.qml").read_text(encoding="utf-8")
    assert "aiBriefProgressBanner" in ai_qml
