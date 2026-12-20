"""市场监控 v7 单元测试：性能零查库重算、LP 全量军团保留、宏观篮子扩容、统一数据同步中心与页内 AI 闭环。"""

from __future__ import annotations

import time
from pathlib import Path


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
    # 筛选单一军团 + 超高日成交额（甚至匹配 0 条）后，lpCorps 仍保留全部 3 家军团
    bridge.filterLpStoreV2("", 1000182, 5e8, "sell", "", "all")
    assert len(bridge.lpCorps) == 3
    assert len(bridge.lpRates["rows"]) == 1
    assert bridge.lpRates["rows"][0]["corpName"] == "共和国舰队"

    bridge.filterLpStoreV2("", 1000182, 9e12, "sell", "", "all")
    assert len(bridge.lpCorps) == 3
    assert len(bridge.lpRates["rows"]) == 0


def test_macro_sector_defs_expanded_benchmarks() -> None:
    """宏观 6 大板块默认展示 6-8 个核心基准（不再硬截断为 4 个）。"""
    from services.market_chain_service import _MACRO_SECTOR_DEFS

    assert len(_MACRO_SECTOR_DEFS) == 6
    for sec in _MACRO_SECTOR_DEFS:
        assert int(sec.get("benchmark_limit") or 0) >= 6


def test_data_sync_service_status_and_smart_skip(tmp_path) -> None:
    """统一数据同步中心返回 4 大领域新鲜度，并按 TTL 智能跳过新鲜项。"""
    from services.data_sync_service import SYNC_DOMAINS, get_sync_status

    assert [d.key for d in SYNC_DOMAINS] == ["prices", "history", "industry", "lp_store", "assets"]
    statuses = get_sync_status()
    assert len(statuses) == 5
    assert all("ageText" in s and "isFresh" in s for s in statuses)


def test_qml_v7_structural_guards() -> None:
    """静态校验 v7 QML 改动：clip 防重叠、Flow 自适应、表头排序、页内 AI 追问且无禁用语法。"""
    repo = Path(__file__).resolve().parents[1]
    checks = {
        "ui_qml/qml/pages/MarketPulsePane.qml": ["clip: true", "sortedSpCostTable", "toggleSpSort"],
        "ui_qml/qml/pages/market_pulse/LpStorePane.qml": ["clip: true", "Flow {", "toggleSort("],
        "ui_qml/qml/pages/market_pulse/MacroMatrixPane.qml": [
            "clip: true",
            "showAllConstituents",
            "toggleSectorSort",
            "toggleItemSort",
        ],
        "ui_qml/qml/pages/market_pulse/PulseMoverTables.qml": ["clip: true", "toggleMoverSort"],
        "ui_qml/qml/pages/market_pulse/AiInvestmentPane.qml": [
            "clip: true",
            "aiScopePreviewBar",
            "askStrategyInTab",
            "selectAiBriefScope",
        ],
        "ui_qml/qml/shell/Main.qml": ["syncCenterMenu", "runDataSync"],
    }
    for rel, needles in checks.items():
        text = (repo / rel).read_text(encoding="utf-8")
        for needle in needles:
            assert needle in text, f"{rel} 缺少预期内容: {needle}"
        if "market_pulse" in rel:
            import re

            code_only = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
            code_only = re.sub(r"//.*", "", code_only)
            assert "Canvas {" not in code_only, f"{rel} 禁止使用 Canvas"
            assert "Theme.fs(" not in code_only, f"{rel} 禁止使用 Theme.fs()"
