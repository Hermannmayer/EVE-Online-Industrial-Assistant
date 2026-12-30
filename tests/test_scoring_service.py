"""评分服务测试 — 合并 test_scoring / test_scoring_core / test_scoring_service

覆盖:
  - 经纪人费率/改单折扣/销售税独立计算
  - 制造评分（结构/ME 浪费/TE 时间/边缘情况/char_config 缺省）
  - 贸易评分（全路径/无价格/边缘情况）
  - cost 联动：solar_system_id 透传 → SCI（含缓存 key 修复）
  - 机库结构加成联动
"""

import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from unittest.mock import patch

import pytest

import services.market.scoring_service as ss
from core.cache import TtlLRUCache
from core.eve_formulas import calc_broker_rate, calc_relist_discount, calc_relist_fee, calc_sales_tax_rate
from core.skill_keys import BROKER_RELATIONS
from domain.formulas import calc_job_cost_fees
from domain.research import ACTIVITY_RESEARCH_TE, research_level_time_seconds
from domain.scoring import BlueprintRecipe, Material, calc_manufacturing_score, calc_reaction_score, calc_trade_score
from services.market import market_index_service as mis
from services.market.scoring_calc import _research_costs_fingerprint
from services.market.scoring_service import ScoringService

DEFAULT_SKILLS = {"工业理论": 5, "高级工业理论": 5, "经纪人关系学": 5, "高级经纪人关系学": 5, "会计学": 5}
DEFAULT_CHAR = {"skills": DEFAULT_SKILLS}


class TestBrokerCalculations:
    """经纪人费率/改单折扣/销售税 独立计算（2025-03/2019-07 现行口径）"""

    def test_calc_broker_rate_default(self, temp_db):
        """无声望、无技能 → NPC 站基准 3%"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        rate = svc._calc_broker_rate({}, {})
        # 3% - 0.3%×0 - 0.03%×0 - 0.02%×0 = 3.0
        assert rate == 3.0

    def test_calc_broker_rate_custom(self, temp_db):
        """高声望 + 满技能 → 3% − 0.3%×5 − 0.03%×9 − 0.02%×8 = 1.07%"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        skills = {"经纪人关系学": 5}
        market_data = {"faction_standing": 9.0, "corp_standing": 8.0}
        rate = svc._calc_broker_rate(skills, market_data)
        assert rate == pytest.approx(1.07)

    def test_calc_relist_discount(self, temp_db):
        """改单折扣 = min(50 + 高级经纪人关系学×6, 100)；V 级 = 80"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        assert svc._calc_relist_discount({"高级经纪人关系学": 5}) == 80.0
        assert svc._calc_relist_discount({"高级经纪人关系学": 0}) == 50.0
        assert svc._calc_relist_discount({"高级经纪人关系学": 10}) == 80.0
        assert svc._calc_relist_discount({}) == 50.0

    def test_calc_sales_tax_rate(self, temp_db):
        """销售税 = 7.5% × (1 - 0.11 × 会计学)"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        assert svc._calc_sales_tax_rate({"会计学": 5}) == pytest.approx(3.375)
        assert svc._calc_sales_tax_rate({"会计学": 0}) == 7.5
        assert svc._calc_sales_tax_rate({}) == 7.5


class TestManufacturingEdgeCases:
    """制造评分 — 缺省/空角色配置时的默认行为"""

    @pytest.mark.parametrize("char_config", [{}, None])
    def test_manufacturing_default_char_config(self, temp_db, char_config):
        """char_config 为 {} 或 None 时全部技能缺省，但内部有 fallback → 仍能算出正利润"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        result = svc.calc_manufacturing_score(
            type_id=2001,
            char_config=char_config,
            mat_source_hub="Jita",
            sell_hub="Jita",
        )
        assert result["status"] == ""
        assert result["score"] > 0
        assert result["profit_per_run"] > 0
        # 技能全部为 0、无声望 → 现行 NPC 站基准 broker_rate=3.0
        assert result["breakdown"]["broker_rate"] == 3.0
        # 会计学=0 → sales_tax_rate=7.5
        assert result["breakdown"]["sales_tax_rate"] == 7.5
        # 高级经纪人关系学=0 → relist_discount=50
        assert result["breakdown"]["relist_discount"] == 50.0


class TestTradeScoreEdgeCases:
    """贸易评分 — 全路径 + 缺省/空角色配置"""

    def test_trade_full_path(self, temp_db):
        """贸易正利润全路径：score/margin/profit_per_m3 均应 >0"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        char_config = {
            "skills": {"经纪人关系学": 5, "高级经纪人关系学": 5, "会计学": 5},
        }
        result = svc.calc_trade_score(
            type_id=2002,
            buy_hub="Jita",
            sell_hub="Jita",
            char_config=char_config,
        )
        assert result["status"] == ""
        assert result["score"] > 0
        assert result["gross_profit"] > 0
        assert result["buy_cost"] > 0
        assert result["sell_revenue"] > 0
        assert result["margin_pct"] > 0
        assert result["profit_per_m3"] > 0

    @pytest.mark.parametrize("char_config", [{}, None])
    def test_trade_default_char_config(self, temp_db, char_config):
        """char_config 为 {} 或 None 时沿用默认值（技能全 0, 声望 5/5），利润仍为正"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        result = svc.calc_trade_score(
            type_id=2002,
            char_config=char_config,
        )
        assert result["status"] == ""
        assert result["score"] > 0
        assert result["gross_profit"] > 0


class TestManufacturingUnitCosts:
    """「这件料自己造要多少钱」—— 三处界面（查看核算 / 采购小助手 / 大表）共用一个取数。

    口径 = 料钱 + 作业费 ÷ 单轮产出，按传入的价格口径与机库设施算（`domain.scoring.cost_per_unit`）。
    """

    def test_manufacturable_items_only(self, temp_db):
        """能造的给出正数（≥ 料钱）；不能造的（矿物等无制造蓝图）**不进结果**。"""
        svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
        costs = svc.manufacturing_unit_costs([2001, 1001], mat_hub="Jita", price_type_mat="sell")
        assert 1001 not in costs, "矿物没有制造蓝图 → 不进结果（界面显示 —，不是 0）"
        # 渡鸦级 1 件：1000×5 + 500×9 = 9500 料钱（作业费只会往上加）
        assert costs[2001] >= 9500

    def test_price_type_and_mult_are_honoured(self, temp_db):
        """按当前价格设置算：买价 < 卖价、材料倍率放大成本（换口径要换数，别命中旧缓存）。"""
        svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
        sell = svc.manufacturing_unit_costs([2001], price_type_mat="sell")[2001]
        buy = svc.manufacturing_unit_costs([2001], price_type_mat="buy")[2001]
        doubled = svc.manufacturing_unit_costs([2001], price_type_mat="sell", mat_mult=2.0)[2001]
        assert buy < sell < doubled

    def test_reaction_products_are_covered(self, db_manager):
        """反应产物（产物只挂 `activity='reaction'`）也要有自制成本。

        只认 manufacturing 会让碳化钨/富勒化合物这类反应产物全显示 `—`，而它们正是
        「自己造还是买」的常见对象（用户的制造计划里一大半材料都是反应产物）。
        """
        with db_manager.connect("ref") as conn:
            conn.execute(
                "CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT, volume REAL DEFAULT 1)"
            )
            conn.execute("CREATE TABLE industry_system_costs (solar_system_id INT, activity TEXT, cost_index REAL)")
            conn.execute("INSERT INTO item VALUES (5001, '反应产物', 'Reacted', 1)")
            conn.execute("INSERT INTO item VALUES (1001, '月矿', 'Moon Ore', 1)")
            conn.execute("INSERT INTO industry_system_costs VALUES (30000142, 'reaction', 0.0)")
        with db_manager.connect("bp") as conn:
            conn.execute(
                "CREATE TABLE blueprint_products (blueprint_type_id INT, activity TEXT, product_type_id INT, quantity INT)"
            )
            conn.execute("CREATE TABLE blueprint_activities (blueprint_type_id INT, activity TEXT, time INT)")
            conn.execute(
                "CREATE TABLE blueprint_materials (blueprint_type_id INT, activity TEXT, material_type_id INT, "
                "quantity INT, wastefactor INT DEFAULT 10)"
            )
            conn.execute("INSERT INTO blueprint_products VALUES (5002, 'reaction', 5001, 5)")
            conn.execute("INSERT INTO blueprint_activities VALUES (5002, 'reaction', 3600)")
            conn.execute("INSERT INTO blueprint_materials VALUES (5002, 'reaction', 1001, 10, 10)")
        with db_manager.connect("mkt") as conn:
            conn.execute(
                "CREATE TABLE market_prices (type_id INT, region_id INT, buy_price REAL, sell_price REAL, "
                "adjusted_price REAL DEFAULT 0, buy_volume INT DEFAULT 0, sell_volume INT DEFAULT 0, fetch_time TEXT)"
            )
            conn.execute("INSERT INTO market_prices VALUES (1001, 10000002, 4, 5, 4, 1000, 1000, '2026-01-01')")
            conn.execute("INSERT INTO market_prices VALUES (5001, 10000002, 100, 120, 100, 100, 100, '2026-01-01')")

        svc = ScoringService(db_manager, TtlLRUCache(max_size=10))
        costs = svc.manufacturing_unit_costs([5001], mat_hub="Jita", price_type_mat="sell")

        # 料钱 10 × 5 = 50 ÷ 单轮产出 5 = 10/件（作业费只会往上加）
        assert costs[5001] >= 10


class TestPriceMultiplier:
    """工具栏「材料/成品倍率」接入评分链路（红框之外：表格成本/利润列同源）。"""

    @staticmethod
    def _metrics(temp_db, cache, **kw) -> dict:
        plan = {"product_type_id": 2001, "me_level": 0, "te_level": 0, "runs": 1, "parallels": 1}
        with patch("core.container.get_container") as m:
            cont = m.return_value
            cont.scoring_service.return_value = ScoringService(temp_db, cache)
            return ScoringService.calculate_plan_metrics(plan, {}, mat_hub="Jita", sell_hub="Jita", **kw)

    def test_material_mult_scales_material_cost(self, temp_db):
        """材料倍率 1.1 → 材料成本 ×1.1，成品价值不变。"""
        base = self._metrics(temp_db, TtlLRUCache(max_size=10))
        up = self._metrics(temp_db, TtlLRUCache(max_size=10), mat_mult=1.1)
        assert base["material_cost"] > 0
        assert up["material_cost"] == pytest.approx(base["material_cost"] * 1.1, rel=1e-6)
        assert up["revenue_per_run"] == pytest.approx(base["revenue_per_run"], rel=1e-6)

    def test_product_mult_scales_revenue(self, temp_db):
        """成品倍率 0.5 → 成品价值 ×0.5，材料成本不变。"""
        base = self._metrics(temp_db, TtlLRUCache(max_size=10))
        down = self._metrics(temp_db, TtlLRUCache(max_size=10), prod_mult=0.5)
        assert base["revenue_per_run"] > 0
        assert down["revenue_per_run"] == pytest.approx(base["revenue_per_run"] * 0.5, rel=1e-6)
        assert down["material_cost"] == pytest.approx(base["material_cost"], rel=1e-6)

    def test_mult_change_not_served_from_stale_cache(self, temp_db):
        """共用同一 cache 时换倍率必须重算 —— facade 的 cache_key 必须含两个倍率。

        回归防线：漏进 cache_key 就会复现「改设置后数字不动」的陈旧缓存缺陷（红框那次同源）。
        """
        cache = TtlLRUCache(max_size=10)
        base = self._metrics(temp_db, cache)
        up = self._metrics(temp_db, cache, mat_mult=1.1)
        assert up["material_cost"] == pytest.approx(base["material_cost"] * 1.1, rel=1e-6)


class TestPlanMetricsSystemCostIndex:
    """成本联动：solar_system_id 透传 → SCI（缓存 key 必须含 system_id）

    说明: 材料 adjusted_price 需非零，否则 eiv=0 时 SCI 对安装费无影响，
    无法区分两个星系的成本差异。
    """

    @staticmethod
    def _prepare(temp_db):
        """插入两个星系的 SCI + 材料 adjusted_price（激活 eiv → 安装费随 SCI 变化）"""
        with temp_db.connect("ref") as conn:
            conn.execute(
                "INSERT INTO industry_system_costs (solar_system_id, activity, cost_index) VALUES (?, 'manufacturing', ?)",
                (30000142, 0.03),
            )
            conn.execute(
                "INSERT INTO industry_system_costs (solar_system_id, activity, cost_index) VALUES (?, 'manufacturing', ?)",
                (30000150, 0.15),
            )
        with temp_db.connect("mkt") as conn:
            conn.execute("UPDATE market_prices SET adjusted_price = 4.0 WHERE type_id = 1001")
            conn.execute("UPDATE market_prices SET adjusted_price = 8.0 WHERE type_id = 1002")

    @staticmethod
    def _metrics(temp_db, cache, plan_data):
        """通过容器调用 calculate_plan_metrics，注入绑定 temp_db 的 ScoringService"""
        svc = ScoringService(temp_db, cache)
        with patch("core.container.get_container") as m:
            cont = m.return_value
            cont.scoring_service.return_value = svc
            return ScoringService.calculate_plan_metrics(plan_data, {}, mat_hub="Jita", sell_hub="Jita")

    def test_breakdown_sci_matches_system_id(self, temp_db):
        """calc_manufacturing_score(system_id=30000150) → breakdown.sci == 0.15"""
        self._prepare(temp_db)
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        result = svc.calc_manufacturing_score(
            type_id=2001,
            char_config={},
            mat_source_hub="Jita",
            sell_hub="Jita",
            system_id=30000150,
        )
        assert result["status"] == ""
        assert result["breakdown"]["sci"] == 0.15

    def test_plan_metrics_matches_direct_scoring_sci(self, temp_db):
        """plan_data.solar_system_id → 内部 calc_manufacturing_score 用同星系 SCI"""
        self._prepare(temp_db)
        cache = TtlLRUCache(max_size=10)
        plan = {
            "product_type_id": 2001,
            "me_level": 0,
            "te_level": 0,
            "runs": 1,
            "parallels": 1,
            "solar_system_id": 30000142,
            "facility_tax": 0.0,  # 显式 0 税，与下方 direct 调用（默认 0）对齐，专注验证 SCI 链路
        }
        metrics = self._metrics(temp_db, cache, plan)

        direct_svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
        direct = direct_svc.calc_manufacturing_score(
            type_id=2001,
            char_config={},
            mat_source_hub="Jita",
            sell_hub="Jita",
            system_id=30000142,
        )
        assert direct["breakdown"]["sci"] == 0.03
        assert metrics["profit"] == round(direct["profit_per_run"], 2)

    def test_no_solar_system_id_falls_back_to_sell_hub(self, temp_db):
        """无 solar_system_id → 走 sell_hub(Jita=30000142) 推断 → 与显式 30000142 结果一致"""
        self._prepare(temp_db)
        cache = TtlLRUCache(max_size=10)
        plan_no_sys = {"product_type_id": 2001, "me_level": 0, "te_level": 0, "runs": 1, "parallels": 1}
        plan_jita = dict(plan_no_sys, solar_system_id=30000142)

        result_fallback = self._metrics(temp_db, cache, plan_no_sys)
        result_jita = self._metrics(temp_db, TtlLRUCache(max_size=10), plan_jita)

        assert result_fallback["profit"] == result_jita["profit"]
        assert result_fallback["profit"] > 0

    def test_same_type_different_system_id_not_cached_together(self, temp_db):
        """缓存 key 必须含 system_id：同 type/me/te/hub 不同星系不串缓存"""
        self._prepare(temp_db)
        cache = TtlLRUCache(max_size=10)
        base = {"product_type_id": 2001, "me_level": 0, "te_level": 0, "runs": 1, "parallels": 1}

        r_low = self._metrics(temp_db, cache, dict(base, solar_system_id=30000142))
        r_high = self._metrics(temp_db, cache, dict(base, solar_system_id=30000150))

        assert r_high["profit"] != r_low["profit"], "不同星系 SCI 不同 → 利润必须不同（缓存 key 含 system_id）"
        assert r_high["profit"] < r_low["profit"], "高 SCI 星系安装费更高 → 利润更低"

    # ── 修复回归：快照为空时从材料机库带出星系（避免回退吉他 SCI） ──

    @staticmethod
    def _create_hangar(temp_db, hangar_id: int, solar_system_id: int | None):
        """建完整 hangars 表（含设施列，供 resolve_hangar_industry_config 读取）并插入测试机库。"""
        with temp_db.connect("user") as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS hangars ("
                "id INTEGER PRIMARY KEY, name TEXT, notes TEXT DEFAULT '', "
                "solar_system_id INTEGER DEFAULT NULL, "
                "facility_type TEXT DEFAULT NULL, facility_tax REAL DEFAULT NULL, rigs TEXT DEFAULT NULL)"
            )
            conn.execute(
                "INSERT OR REPLACE INTO hangars (id, name, solar_system_id) VALUES (?, ?, ?)",
                (hangar_id, f"机库{hangar_id}", solar_system_id),
            )

    def test_plan_metrics_derives_system_from_mat_hangar(self, temp_db):
        """无 solar_system_id + mat_hangar_id（机库在 30000150）→ 推导机库星系 SCI(0.15)"""
        self._prepare(temp_db)
        self._create_hangar(temp_db, 1, 30000150)
        cache = TtlLRUCache(max_size=10)
        plan = {
            "product_type_id": 2001,
            "me_level": 0,
            "te_level": 0,
            "runs": 1,
            "parallels": 1,
            "facility_tax": 0.0,
            "mat_hangar_id": 1,
        }
        metrics = self._metrics(temp_db, cache, plan)
        assert metrics["breakdown"]["sci"] == 0.15, "应从材料机库带出星系(30000150)的 SCI"
        assert metrics["solar_system_id"] == 30000150

    def test_plan_metrics_snapshot_takes_precedence_over_mat_hangar(self, temp_db):
        """既有 solar_system_id 快照又绑定机库 → 快照优先（手动覆盖不被机库覆盖）"""
        self._prepare(temp_db)
        self._create_hangar(temp_db, 1, 30000150)
        cache = TtlLRUCache(max_size=10)
        plan = {
            "product_type_id": 2001,
            "me_level": 0,
            "te_level": 0,
            "runs": 1,
            "parallels": 1,
            "facility_tax": 0.0,
            "mat_hangar_id": 1,
            "solar_system_id": 30000142,  # 快照（如手动设置设施星系）→ 用 0.03
        }
        metrics = self._metrics(temp_db, cache, plan)
        assert metrics["breakdown"]["sci"] == 0.03
        assert metrics["solar_system_id"] == 30000142

    def test_plan_metrics_mat_hangar_without_system_falls_back_to_sell_hub(self, temp_db):
        """材料机库未设星系 → 仍回退 sell_hub(吉他 30000142)，不报错"""
        self._prepare(temp_db)
        self._create_hangar(temp_db, 1, None)
        cache = TtlLRUCache(max_size=10)
        plan = {
            "product_type_id": 2001,
            "me_level": 0,
            "te_level": 0,
            "runs": 1,
            "parallels": 1,
            "mat_hangar_id": 1,
        }
        metrics = self._metrics(temp_db, cache, plan)
        assert metrics["breakdown"]["sci"] == 0.03  # 回落 sell_hub → 30000142
        assert metrics["solar_system_id"] == 30000142

    def test_research_cost_cache_keyed_by_system(self, temp_db):
        """研究成本缓存 key 必须含 solar_system_id：不同星系研究成本不串缓存"""
        from services.market import scoring_service as ss

        ss._research_cost_cache.invalidate()
        try:
            calls: list[int | None] = []
            with patch("services.industry.research_calculator.research_cost_for_item") as mock_r:

                def fake_rf(conn, type_id, *, solar_system_id=None):
                    calls.append(solar_system_id)
                    return 1.0 if solar_system_id == 30000142 else 2.0

                mock_r.side_effect = fake_rf
                v1 = ss._research_cost_cached(temp_db, 2001, solar_system_id=30000142)
                v2 = ss._research_cost_cached(temp_db, 2001, solar_system_id=30000150)
                v1_again = ss._research_cost_cached(temp_db, 2001, solar_system_id=30000142)

            assert v1 == 1.0 and v2 == 2.0 and v1_again == 1.0
            # 同 type 不同星系各自缓存；同一星系第二次命中缓存不再查询
            assert calls == [30000142, 30000150]
        finally:
            ss._research_cost_cache.invalidate()


class TestHangarStructureBonus:
    """机库结构加成联动 — structure_mat_saving / structure_time_mod / 设施税"""

    @staticmethod
    def _prepare(temp_db):
        """建 hangars(v6) + structure_rigs + 机库配置（raitaru + 材料效率I(-2%)）"""
        with temp_db.connect("user") as conn:
            conn.executescript(
                """
                CREATE TABLE hangars (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    notes TEXT DEFAULT '',
                    solar_system_id INTEGER DEFAULT NULL,
                    facility_type TEXT DEFAULT NULL,
                    facility_tax REAL DEFAULT NULL,
                    rigs TEXT DEFAULT NULL
                );
                INSERT INTO hangars (id, name, facility_type, facility_tax, rigs)
                VALUES (1, '制造仓', 'raitaru', 0.5, '[43920]');
                INSERT INTO hangars (id, name, facility_type) VALUES (2, 'NPC仓', 'npc');
                """
            )
        with temp_db.connect("ref") as conn:
            conn.executescript(
                """
                CREATE TABLE structure_rigs (
                    type_id INTEGER PRIMARY KEY,
                    mat_bonus REAL DEFAULT 0.0,
                    time_bonus REAL DEFAULT 0.0
                );
                INSERT INTO structure_rigs VALUES (43920, -2.0, 0.0);
                """
            )

    @staticmethod
    def _metrics(temp_db, cache, plan_data):
        svc = ScoringService(temp_db, cache)
        with patch("core.container.get_container") as m:
            cont = m.return_value
            cont.scoring_service.return_value = svc
            return ScoringService.calculate_plan_metrics(plan_data, {}, mat_hub="Jita", sell_hub="Jita")

    def test_mat_saving_affects_materials(self, temp_db):
        """structure_mat_saving=0.98 → 材料量 ceil(1000×0.98)=980"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        r1 = svc.calc_manufacturing_score(type_id=2001, char_config={})
        r2 = svc.calc_manufacturing_score(type_id=2001, char_config={}, structure_mat_saving=0.98)
        m1 = {m["type_id"]: m["qty"] for m in r1["materials"]}
        m2 = {m["type_id"]: m["qty"] for m in r2["materials"]}
        assert m2[1001] == 980
        assert m2[1001] < m1[1001]

    def test_plan_metrics_uses_hangar_config(self, temp_db):
        """机库 raitaru + 材料效率I → mat 0.99×0.98、time 0.85、cost 0.97、税 0.5"""
        self._prepare(temp_db)
        cache = TtlLRUCache(max_size=10)
        plan = {
            "product_type_id": 2001,
            "me_level": 0,
            "te_level": 0,
            "runs": 1,
            "parallels": 1,
            "mat_hangar_id": 1,
        }
        metrics = self._metrics(temp_db, cache, plan)
        assert metrics["structure_mat_saving"] == pytest.approx(0.99 * 0.98, abs=1e-3)
        assert metrics["structure_time_mod"] == pytest.approx(0.85, abs=1e-3)
        assert metrics["structure_cost_mult"] == pytest.approx(0.97, abs=1e-3)
        assert metrics["facility_tax_pct"] == pytest.approx(0.5)

    def test_facility_tax_precedence(self, temp_db):
        """计划显式 facility_tax > 机库税"""
        self._prepare(temp_db)
        cache = TtlLRUCache(max_size=10)
        plan = {
            "product_type_id": 2001,
            "me_level": 0,
            "te_level": 0,
            "runs": 1,
            "parallels": 1,
            "mat_hangar_id": 1,
            "facility_tax": 2.0,
        }
        metrics = self._metrics(temp_db, cache, plan)
        assert metrics["facility_tax_pct"] == 2.0

    def test_no_hangar_default_tax_npc(self, temp_db):
        """无机库 → 设施税兜底 NPC 0.25%"""
        cache = TtlLRUCache(max_size=10)
        plan = {
            "product_type_id": 2001,
            "me_level": 0,
            "te_level": 0,
            "runs": 1,
            "parallels": 1,
        }
        metrics = self._metrics(temp_db, cache, plan)
        assert metrics["facility_tax_pct"] == pytest.approx(0.25)

    def test_structure_cached_separately(self, temp_db):
        """缓存 key 含 structure 参数：不同加成不串缓存"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        r_low = svc.calc_manufacturing_score(type_id=2001, char_config={})
        r_high = svc.calc_manufacturing_score(type_id=2001, char_config={}, structure_mat_saving=0.5)
        mat_low = {m["type_id"]: m["qty"] for m in r_low["materials"]}
        mat_high = {m["type_id"]: m["qty"] for m in r_high["materials"]}
        assert mat_low[1001] == 1000
        assert mat_high[1001] == 500  # ceil(1000×0.5)


# ════════════════════════════════════════════════════════════════
#  制造评分 — 结构验证 / ME 浪费 / TE 时间
# ════════════════════════════════════════════════════════════════


class TestCalcManufacturingScore:
    """calc_manufacturing_score 返回结构验证"""

    def test_valid_data_returns_correct_keys(self, temp_db):
        """正常数据应返回完整的结果字典"""
        svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
        result = svc.calc_manufacturing_score(
            type_id=2001,
            char_config=DEFAULT_CHAR,
            mat_source_hub="Jita",
            sell_hub="Jita",
        )
        # 必须包含的顶层 key
        expected_keys = {
            "score",
            "profit_per_run",
            "margin_pct",
            "isk_per_hour",
            "cost_per_unit",
            "revenue_per_unit",
            "hours_per_run",
            "status",
            "breakdown",
            "materials",
        }
        assert expected_keys.issubset(result.keys())
        assert result["score"] > 0
        assert result["profit_per_run"] > 0
        assert result["materials"]  # 非空

    def test_breakdown_contains_cost_keys(self, temp_db):
        """breakdown 应包含费用相关字段（安装费按游戏类目拆分）"""
        svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
        result = svc.calc_manufacturing_score(
            type_id=2002,
            char_config=DEFAULT_CHAR,
            bp_me=5,
            bp_te=10,
        )
        keys = result["breakdown"]
        # 新 breakdown 有 material_cost / installation_fee / eiv / scc_surcharge
        assert "material_cost" in keys
        assert "installation_fee" in keys
        assert "eiv" in keys
        assert "scc_surcharge" in keys
        # 材料信息在 materials 列表中
        assert "materials" in result
        assert len(result["materials"]) > 0
        assert "wastefactor" in result["materials"][0]

    def test_no_price_returns_status(self, temp_db):
        """成品无市场价格时返回 status=no_price"""
        svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
        # Mock get_price 以模拟无价格场景（避免连接缓存导致的可见性问题）
        with patch("repositories.market_repository.MarketRepository.get_price", return_value=None):
            result = svc.calc_manufacturing_score(type_id=2001, char_config=DEFAULT_CHAR)
        assert result["status"] == "no_price"
        assert result["score"] == 0.0


class TestManufacturingScore:
    """制造评分 — 利润/蓝图/ME/亏本场景"""

    def _score(self, db, **kw):
        return ScoringService(db, TtlLRUCache(max_size=10)).calc_manufacturing_score(
            type_id=2001,
            char_config={"skills": DEFAULT_SKILLS},
            mat_source_hub="Jita",
            sell_hub="Jita",
            price_type_mat="sell",
            price_type_prod="sell",
            **kw,
        )

    def test_preload_matches_per_material_lookup(self, temp_db):
        """材料价格批量预取 == 逐材料查询（结果逐字段一致）

        批量预取把逐材料的取价/EIV 合成一次 IN 查询（实测每件省掉约 9.6 次 SQL）。
        把预取关掉（返回空 dict → provider 回落单条查询）应得到完全相同的结果。
        """
        with temp_db.connect("mkt") as conn:  # 让 EIV 路径真的参与计算
            conn.execute("UPDATE market_prices SET adjusted_price = 6.0 WHERE type_id = 1001")

        preloaded = self._score(temp_db)
        with patch("services.market.scoring_calc._preload_material_prices", return_value={}):
            per_material = self._score(temp_db)

        assert per_material == preloaded

    def test_precomputed_research_costs_match_inline(self, temp_db):
        """整批预取的研究成本 == 逐件现算（批量路径不得改变评分）"""
        from services.industry.research_calculator import research_costs_batch

        ref = self._score(temp_db)
        with temp_db.connect("bp") as conn:
            costs = research_costs_batch(conn, [2001], solar_system_id=None)

        assert self._score(temp_db, research_costs=costs) == ref

    def test_profitable_item(self, temp_db):
        """渡鸦级应产出正利润"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        result = svc.calc_manufacturing_score(
            type_id=2001,
            char_config={"skills": DEFAULT_SKILLS},
            mat_source_hub="Jita",
            sell_hub="Jita",
            price_type_mat="sell",
            price_type_prod="sell",
        )
        assert result["status"] == ""
        assert result["score"] > 0
        assert result["profit_per_run"] > 0
        assert result["margin_pct"] > 0
        assert "materials" in result
        assert len(result["materials"]) == 2

    def test_no_blueprint_returns_status(self, temp_db):
        """无蓝图的物品返回 'no_blueprint'"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        result = svc.calc_manufacturing_score(
            type_id=99999,
            char_config={"skills": DEFAULT_SKILLS},
        )
        assert result["status"] == "no_blueprint"
        assert result["score"] == 0.0

    def test_me_reduces_waste(self, temp_db):
        """ME 10 材料用量应少于 ME 0"""
        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        result_me0 = svc.calc_manufacturing_score(
            type_id=2002,
            char_config={"skills": DEFAULT_SKILLS},
            bp_me=0,
            mat_source_hub="Jita",
            sell_hub="Jita",
        )
        result_me10 = svc.calc_manufacturing_score(
            type_id=2002,
            char_config={"skills": DEFAULT_SKILLS},
            bp_me=10,
            mat_source_hub="Jita",
            sell_hub="Jita",
        )
        me0_qty = result_me0["materials"][0]["qty"]
        me10_qty = result_me10["materials"][0]["qty"]
        # ME10 材料用量应少于 ME0
        assert me0_qty > me10_qty
        # 材料明细里只有原始的 wastefactor（SDE 字段），没有另算的减成比值 ——
        # 曾经有个 `waste_factor`（单轮比值）与材料明细的整批减成口径不一致，已删
        assert "wastefactor" in result_me10["materials"][0]
        assert "waste_factor" not in result_me10["materials"][0]

    def test_unprofitable_scores_zero(self, temp_db):
        """材料成本超成品售价时 score 为 0"""
        # 把渡鸦级卖价压到极低，但材料价保持高位 → 必然亏本
        mkt = temp_db.direct_connect("mkt")
        mkt.execute("UPDATE market_prices SET sell_price = 1 WHERE type_id = 2001 AND region_id = 10000002")
        mkt.commit()
        mkt.close()

        cache = TtlLRUCache(max_size=10)
        svc = ScoringService(temp_db, cache)
        result = svc.calc_manufacturing_score(
            type_id=2001,
            char_config={"skills": DEFAULT_SKILLS},
            mat_source_hub="Jita",
            sell_hub="Jita",
            price_type_mat="sell",
            price_type_prod="sell",
        )
        assert result["status"] == ""
        assert result["score"] == 0.0
        assert result["profit_per_run"] <= 0


def test_me_and_te_reduce_waste_and_time(temp_db):
    """ME/TE 越高：材料越省、耗时越短、ISK/h 越高。

    材料公式的数值锚点在 test_manufacturing_calculator_golden.py；制造时长锚点在同文件的
    test_production_time_* 用例（05-2 修复后）。这里只验评分链路的单调方向，
    确保 ME/TE 参数真的接进了 calc_manufacturing_score。
    """
    svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
    r_low = svc.calc_manufacturing_score(type_id=2002, char_config=DEFAULT_CHAR, bp_me=0, bp_te=0)
    r_high = svc.calc_manufacturing_score(type_id=2002, char_config=DEFAULT_CHAR, bp_me=10, bp_te=20)

    low_qty = r_low["materials"][0]["qty"]
    high_qty = r_high["materials"][0]["qty"]
    assert low_qty > high_qty, "ME10 材料用量应少于 ME0"

    assert r_low["materials"][0]["wastefactor"] == 10

    assert r_high["hours_per_run"] < r_low["hours_per_run"], "TE20 应比 TE0 耗时更短"
    assert r_high["isk_per_hour"] > r_low["isk_per_hour"]


def test_manufacturing_includes_bound_bpc_cost_per_run(temp_db):
    """回归：计划绑定的 BPC 有 cost_per_run（T2 发明蓝图成本）时，制造成本必须计入它。

    链路：`plan_blueprint_bindings JOIN user_blueprints.cost_per_run` →
    `calc_manufacturing_score(research_costs={type_id: cost})`。未绑定 BPC 的计划
    保持原「按市场重算研究成本」口径，数值零漂移。
    """
    from unittest.mock import patch

    with temp_db.connect("user") as conn:
        conn.execute("CREATE TABLE user_blueprints (id INTEGER PRIMARY KEY, is_bpo INTEGER, cost_per_run REAL)")
        conn.execute("INSERT INTO user_blueprints VALUES (11, 0, 5000.0)")
        conn.execute("CREATE TABLE plan_blueprint_bindings (plan_id INTEGER, blueprint_id INTEGER)")
        conn.execute("INSERT INTO plan_blueprint_bindings VALUES (1, 11)")

    svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
    base_plan = {"product_type_id": 2001, "me_level": 0, "te_level": 0, "runs": 1, "parallels": 1}

    def _calc(plan):
        with patch("core.container.get_container") as m:
            m.return_value.scoring_service.return_value = svc
            return ScoringService.calculate_plan_metrics(plan, {"skills": {}}, mat_hub="Jita", sell_hub="Jita")

    with_bpc = _calc({**base_plan, "id": 1})  # 绑定了 cost=5000 的 BPC
    without_bpc = _calc({**base_plan, "id": 2})  # 无绑定

    assert with_bpc["breakdown"]["research_cost"] == pytest.approx(5000.0)
    assert without_bpc["breakdown"]["research_cost"] != pytest.approx(5000.0)
    # runs=1、parallels=1 → 计划利润差 = 研究成本差
    assert with_bpc["profit"] == pytest.approx(
        without_bpc["profit"] + (without_bpc["breakdown"]["research_cost"] - 5000.0)
    )


# ════════════════════════════════════════════════════════════════
#  贸易评分
# ════════════════════════════════════════════════════════════════


class TestTradeScoreBasic:
    """calc_trade_score 基本逻辑"""

    def test_basic_trade_returns_structure(self, temp_db):
        """有价格的物品应返回完整结构"""
        svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
        result = svc.calc_trade_score(
            type_id=2002,
            buy_hub="Jita",
            sell_hub="Jita",
            char_config=DEFAULT_CHAR,
        )
        assert result["status"] == ""
        assert result["score"] > 0
        assert result["buy_cost"] > 0
        assert result["sell_revenue"] > 0
        assert result["gross_profit"] != 0  # 可正可负

    def test_no_price_returns_status(self, temp_db):
        """无价格返回 status=no_price"""
        svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
        result = svc.calc_trade_score(type_id=99999, char_config=DEFAULT_CHAR)
        assert result["status"] == "no_price"
        assert result["score"] == 0.0


def test_relist_fee_is_two_part_official_formula():
    """改单费 = 涨价差额×全额费率 + 新总价×费率×(1−改单折扣)（官方两段式）。

    旧实现只对差额乘折扣、且漏掉「新总价」那一段 → 卖出成本系统性少算。
    """
    from core.eve_formulas import calc_relist_fee

    # 1 亿售价、涨 1000 万；费率 2.75%、改单折扣 80%（高级经纪人关系学 V）
    fee = calc_relist_fee(new_total=1e8, price_increase=1e7, broker_rate_pct=2.75, relist_discount_pct=80)
    assert fee == pytest.approx(1e7 * 0.0275 + 1e8 * 0.0275 * 0.2)  # 275,000 + 550,000

    # 降价（差额 ≤ 0）只收第二段
    assert calc_relist_fee(1e8, -5e6, 2.75, 80) == pytest.approx(1e8 * 0.0275 * 0.2)
    # 无折扣时第二段按全额收
    assert calc_relist_fee(1000.0, 0.0, 3.0, 0) == pytest.approx(30.0)


def test_trade_score_sell_side_uses_two_part_relist():
    """卖出侧改单费 = 差额全额段 + 新总价折扣段（官方两段式），不再只对差额打折。"""
    from domain.scoring import calc_trade_score

    class _Prices:
        def get_price(self, type_id, price_type, hub=None):
            return None

        def get_volume(self, type_id, vol_type="total", hub=None):
            return 1_000_000

        def get_system_cost_index(self, system_id, activity="manufacturing", hub="Jita"):
            return 0.0

        def get_adjusted_price(self, type_id):
            return None

    result = calc_trade_score(
        type_id=1,
        buy_price=100.0,
        sell_price=200.0,
        volume_m3=1.0,
        prices=_Prices(),
        char_config={"skills": {}, "market": {"jita": {"faction_standing": 0.0, "corp_standing": 0.0}}},
        buy_hub="Jita",
        sell_hub="Jita",
        quantity=1,
    )
    # broker 3%（技能 0/无声望）、改单折扣 50%、销售税 7.5%
    # 买：初始 3% + 同价改单 3%×0.5 = 4.5% → 100×1.045
    assert result["buy_cost"] == pytest.approx(104.5)
    # 卖：初始 3% + 差额 (100/200)×3% + 新总价 3%×0.5 + 税 7.5% = 13.5% → 200×0.865
    # 旧实现（差额乘折扣）只有 3% + 0.75% + 7.5% = 11.25% → 177.5（高估收入 4.5）
    assert result["sell_revenue"] == pytest.approx(173.0)


# ════════════════════════════════════════════════════════════════
#  缓存 / 参数化
# ════════════════════════════════════════════════════════════════


class TestCache:
    def test_expired_returns_none(self):
        """过期缓存返回 None（全仓唯一的 TTL 过期用例）"""
        cache = TtlLRUCache(max_size=10, ttl_seconds=-1)  # 立即过期
        cache.set("key1", {"a": 1})
        assert cache.get("key1") is None

    def test_get_set_evict_and_invalidate(self):
        """基本读写、超 max_size 淘汰最旧、invalidate 清空"""
        cache = TtlLRUCache(max_size=3, ttl_seconds=3600)
        cache.set("a", {"i": 0})
        assert cache.get("a") == {"i": 0}
        assert cache.get("missing") is None
        for i in range(1, 5):
            cache.set(f"key{i}", {"i": i})
        assert cache.get("a") is None  # 最旧被淘汰
        assert cache.get("key4") == {"i": 4}
        assert len(cache) <= 3
        cache.invalidate()
        assert cache.get("key4") is None


@pytest.mark.parametrize("me,te,expected_min_score", [(0, 0, 50), (5, 5, 60), (10, 20, 70)])
def test_manufacturing_me_te_param(temp_db, me, te, expected_min_score):
    """ME/TE 越高，综合评分下限越高"""
    cache = TtlLRUCache(max_size=10)
    svc = ScoringService(temp_db, cache)
    result = svc.calc_manufacturing_score(
        type_id=2001,
        char_config={"skills": DEFAULT_SKILLS},
        bp_me=me,
        bp_te=te,
        mat_source_hub="Jita",
        sell_hub="Jita",
    )
    assert result["status"] == ""
    assert result["score"] >= expected_min_score


def test_profitable_trade_score_above_min(temp_db):
    """有利可图的贸易评分应大于 0，且 sell_revenue > buy_cost"""
    cache = TtlLRUCache(max_size=10)
    svc = ScoringService(temp_db, cache)
    result = svc.calc_trade_score(
        type_id=2002,
        buy_hub="Jita",
        sell_hub="Jita",
        char_config={"skills": DEFAULT_SKILLS},
    )
    assert result["score"] >= 0
    assert result["buy_cost"] > 0
    assert result["sell_revenue"] > result["buy_cost"]


def test_manufacturing_breakdown_keys(temp_db):
    """制造评分 breakdown 应包含所有关键子项"""
    cache = TtlLRUCache(max_size=10)
    svc = ScoringService(temp_db, cache)
    result = svc.calc_manufacturing_score(
        type_id=2001,
        char_config={"skills": DEFAULT_SKILLS},
        mat_source_hub="Jita",
        sell_hub="Jita",
    )
    assert "profit_score" in result["breakdown"]
    assert "volume_score" in result["breakdown"]
    assert "efficiency_score" in result["breakdown"]
    assert "material_cost" in result["breakdown"]


@pytest.mark.parametrize("invalid_price_type", ["nonexistent", "invalid", ""])
def test_price_type_nonexistent(temp_db, invalid_price_type):
    """不存在的价格类型应返回 no_price 状态（score=0, status='no_price'）"""
    cache = TtlLRUCache(max_size=10)
    svc = ScoringService(temp_db, cache)
    result = svc.calc_manufacturing_score(
        type_id=2001,
        char_config={"skills": DEFAULT_SKILLS},
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        price_type_prod=invalid_price_type,
    )
    # 产品价格使用无效类型 → get_price 返回 None → 标记 no_price
    assert result["status"] == "no_price", f"expected no_price for price_type={invalid_price_type!r}"
    assert result["score"] == 0.0
    assert result["profit_per_run"] == 0.0


def test_price_type_nonexistent_trade(temp_db):
    """贸易评分中不存在的价格类型应返回 no_price 状态"""
    cache = TtlLRUCache(max_size=10)
    svc = ScoringService(temp_db, cache)
    result = svc.calc_trade_score(
        type_id=2002,
        buy_hub="Jita",
        sell_hub="Jita",
        buy_price_type="nonexistent",
        sell_price_type="sell",
        char_config={"skills": DEFAULT_SKILLS},
    )
    assert result["status"] == "no_price"
    assert result["score"] == 0.0
    assert result["buy_cost"] == 0.0


# ════════════════════════════════════════════════════════════════
#  评分缓存 — 基于 TtlLRUCache（自 test_scoring_cache 并入）
# ════════════════════════════════════════════════════════════════

# 模块级 patch 的符号（测试桩替换后必须恢复，避免污染其他测试文件）
_PATCHED_SYMBOLS = ("get_price", "get_adjusted_price", "get_volume", "get_system_cost_index")


@pytest.fixture(autouse=True)
def _restore_module_symbols():
    """每个测试结束后恢复被桩替换的 MarketRepository 方法"""
    from repositories.market_repository import MarketRepository

    orig_ss = {name: getattr(ss, name) for name in _PATCHED_SYMBOLS}
    orig_mr = {name: getattr(MarketRepository, name) for name in _PATCHED_SYMBOLS if hasattr(MarketRepository, name)}
    yield
    for name, orig in orig_ss.items():
        setattr(ss, name, orig)
    for name, orig in orig_mr.items():
        setattr(MarketRepository, name, orig)


def _patch_module_stubs(stubs: dict):
    """用桩替换模块级函数与 MarketRepository 方法（由 autouse fixture 负责恢复）"""
    from repositories.market_repository import MarketRepository

    for name, stub in stubs.items():
        setattr(ss, name, stub)
        if hasattr(MarketRepository, name):

            def _make_method(fn):
                return lambda self, *args, **kwargs: fn(*args, **kwargs)

            setattr(MarketRepository, name, _make_method(stub))


def _make_mfg_svc(cache):
    """构造 ScoringService 子类：桩掉数据访问，跑真实缓存逻辑

    注意：材料价格走**批量预取**（scoring_calc._preload_material_prices 直接查
    market_prices），不会被下面 `_patch_module_stubs` 的桩拦住 —— 所以假库里必须
    放一行与桩同值的材料价格，否则这里会去查一张不存在的表。
    """
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE blueprint_products (blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER, quantity INTEGER);
        CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER);
        CREATE TABLE blueprint_materials (blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER, wastefactor INTEGER DEFAULT 10);
        CREATE TABLE blueprint_skills (blueprint_type_id INTEGER, activity TEXT, skill_type_id INTEGER, level INTEGER);
        CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT);
        CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL,
                                    adjusted_price REAL DEFAULT 0.0, buy_volume INTEGER DEFAULT 0,
                                    sell_volume INTEGER DEFAULT 0, fetch_time TEXT);
        """
    )
    db.execute("INSERT INTO blueprint_products VALUES (1, 'manufacturing', 12345, 1)")
    db.execute("INSERT INTO blueprint_activities VALUES (1, 'manufacturing', 1000)")
    db.execute("INSERT INTO blueprint_materials VALUES (1, 'manufacturing', 34, 10, 10)")
    # 材料 34 在 Jita 的价格 —— 与 _stub_get_price / _stub_get_adjusted_price 同值
    db.execute("INSERT INTO market_prices VALUES (34, 10000002, 100.0, 100.0, 100.0, 0, 0, '2026-01-01 00:00:00')")
    db.commit()

    class FakeConnMgr:
        def connect(self, *_names):
            return db

    class FakeSvc(ss.ScoringService):
        def __init__(self):
            super().__init__(db=FakeConnMgr(), cache=cache)  # type: ignore[arg-type]

    def _stub_get_price(type_id, price_type, hub=None, _db=None):
        # 产品(12345)高价 2000，材料(34)低价 100 → 正利润（覆盖安装费约 92 ISK）
        return 2000.0 if type_id == 12345 else 100.0

    def _stub_get_adjusted_price(type_id, _db=None):
        return 100.0

    def _stub_get_volume(type_id, vol_type="total", hub=None, _db=None):
        return 10000

    def _stub_get_sci(system_id, activity="manufacturing", _db=None, hub="Jita"):
        return 0.05

    _patch_module_stubs(
        {
            "get_price": _stub_get_price,
            "get_adjusted_price": _stub_get_adjusted_price,
            "get_volume": _stub_get_volume,
            "get_system_cost_index": _stub_get_sci,
        }
    )

    return FakeSvc()


def test_manufacturing_score_caches_result():
    """calc_manufacturing_score 成功结果应写入缓存（二次调用命中，不重算）"""
    cache = TtlLRUCache(max_size=100, ttl_seconds=3600)
    svc = _make_mfg_svc(cache)

    from services.market import scoring_calc as sc

    orig_gbm = ss.get_blueprint_materials
    calls = {"n": 0}

    def _counting_gbm(conn, bp_id):
        calls["n"] += 1
        return orig_gbm(conn, bp_id)

    ss.get_blueprint_materials = _counting_gbm
    sc.get_blueprint_materials = _counting_gbm
    try:
        r1 = svc.calc_manufacturing_score(12345, {}, mat_source_hub="Jita", sell_hub="Jita", bp_me=0, bp_te=0)
        r2 = svc.calc_manufacturing_score(12345, {}, mat_source_hub="Jita", sell_hub="Jita", bp_me=0, bp_te=0)
    finally:
        ss.get_blueprint_materials = orig_gbm
        sc.get_blueprint_materials = orig_gbm

    assert r1["score"] > 0
    assert r2["score"] > 0
    assert calls["n"] == 1, "第二次调用应命中缓存（不重算）"


def test_manufacturing_score_does_not_cache_failure():
    """失败结果（status=no_price）不应写入缓存"""
    cache = TtlLRUCache(max_size=100, ttl_seconds=3600)
    svc = ss.ScoringService(db=None, cache=cache)  # type: ignore[arg-type]
    orig = ss.ScoringService.calc_manufacturing_score

    def _failed(self, *args, **kwargs):
        return {"score": 0.0, "status": "no_price"}

    ss.ScoringService.calc_manufacturing_score = _failed  # type: ignore[method-assign]
    try:
        svc.calc_manufacturing_score(1, {})
    finally:
        ss.ScoringService.calc_manufacturing_score = orig

    assert len(cache) == 0, "失败结果不应被缓存"


def test_invalidate_cache_clears_after_price_update():
    """价格更新后 invalidate_cache 应清空缓存"""
    cache = TtlLRUCache(max_size=100, ttl_seconds=3600)
    svc = ss.ScoringService(db=None, cache=cache)  # type: ignore[arg-type]
    cache.set("k1", {"score": 1.0})
    cache.set("k2", {"score": 2.0})

    svc.invalidate_cache()

    assert cache.get("k1") is None
    assert cache.get("k2") is None


def test_trade_score_caches_result():
    """calc_trade_score 成功结果应写入缓存（桩掉数据访问，跑真实方法）"""
    import sqlite3

    cache = TtlLRUCache(max_size=100, ttl_seconds=3600)

    db = sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE item (type_id INTEGER PRIMARY KEY, volume REAL);")
    db.execute("INSERT INTO item VALUES (12345, 0.5)")
    db.commit()

    class FakeConnMgr:
        def connect(self, *_names):
            return db

    class FakeSvc(ss.ScoringService):
        def __init__(self):
            super().__init__(db=FakeConnMgr(), cache=cache)  # type: ignore[arg-type]

    calls = {"n": 0}

    def _stub_get_price(type_id, price_type, hub=None, _db=None):
        calls["n"] += 1
        # 买入价 100（买），卖出价 200（卖）→ 正毛利
        return 100.0 if price_type == "buy" else 200.0

    def _stub_get_volume(type_id, vol_type="total", hub=None, _db=None):
        return 10000

    _patch_module_stubs({"get_price": _stub_get_price, "get_volume": _stub_get_volume})

    svc = FakeSvc()
    r1 = svc.calc_trade_score(12345, "Jita", "Jita", char_config={})
    calls_after_first = calls["n"]
    r2 = svc.calc_trade_score(12345, "Jita", "Jita", char_config={})
    assert r1["score"] > 0
    assert r2["score"] > 0
    assert len(cache) == 1, "成功结果应写入缓存"
    assert calls["n"] == calls_after_first, "二次调用应命中缓存（不重新取价）"


class TestPerLineCalculation:
    """并行产线逐线计算：各线按自己绑定蓝图的 ME/TE 独立结算。"""

    @staticmethod
    def _metrics(temp_db, cache, **plan_extra) -> dict:
        plan = {"product_type_id": 2001, "me_level": 0, "te_level": 0, "runs": 1, "parallels": 2}
        plan.update(plan_extra)
        with patch("core.container.get_container") as m:
            cont = m.return_value
            cont.scoring_service.return_value = ScoringService(temp_db, cache)
            return ScoringService.calculate_plan_metrics(plan, {}, mat_hub="Jita", sell_hub="Jita")

    @staticmethod
    def _fresh():
        return TtlLRUCache(max_size=10)

    def test_uniform_equal_to_plan_level_is_unchanged(self, temp_db):
        """各线与**计划级**全等 → 走单次路径，结果与不带 line_levels 逐值一致。"""
        base = self._metrics(temp_db, self._fresh())
        same = self._metrics(temp_db, self._fresh(), line_levels=[(0, 0), (0, 0)])
        assert same == base

    def test_uniform_but_differs_from_plan_level_goes_per_line(self, temp_db):
        """**短路条件回归防线**：各线彼此一致但与计划级不同 → 必须走逐线。

        若短路写成「各线彼此一致就走单次」，绑的 5 张都是 ME5、计划级写 0 时会走单次用 0
        —— 用户报的「绑了等级不生效」原样复现。
        """
        base = self._metrics(temp_db, self._fresh())
        per_line = self._metrics(temp_db, self._fresh(), line_levels=[(5, 0), (5, 0)])

        assert per_line["material_cost"] < base["material_cost"]  # ME5 比 ME0 省料
        assert per_line.get("materials_all_lines"), "逐线路径必须带各线合计材料"

    def test_material_is_sum_of_lines(self, temp_db):
        """两条线 ME 不同 → 材料 = 各线之和（而不是某一条 × 2）。"""
        m0 = self._metrics(temp_db, self._fresh(), line_levels=[(0, 0), (0, 0)])["material_cost"] / 2
        m5 = self._metrics(temp_db, self._fresh(), line_levels=[(5, 0), (5, 0)])["material_cost"] / 2

        mixed = self._metrics(temp_db, self._fresh(), line_levels=[(0, 0), (5, 0)])["material_cost"]

        assert mixed == pytest.approx(m0 + m5)

    def test_time_is_max_of_lines(self, temp_db):
        """并行同时跑 → 总时长取**最慢那条**，不是求和。"""
        t0 = self._metrics(temp_db, self._fresh(), line_levels=[(0, 0), (0, 0)])["calculated_time"]
        t20 = self._metrics(temp_db, self._fresh(), line_levels=[(0, 20), (0, 20)])["calculated_time"]

        mixed = self._metrics(temp_db, self._fresh(), line_levels=[(0, 0), (0, 20)])["calculated_time"]

        assert mixed == pytest.approx(max(t0, t20))

    def test_margin_uses_same_formula_as_single(self, temp_db):
        """利润率必须与单线同式（Σ利润 / Σ总成本），否则两分支切换时数值跳变。"""
        uniform = self._metrics(temp_db, self._fresh(), line_levels=[(5, 10), (5, 10)])
        single = self._metrics(temp_db, self._fresh(), me_level=5, te_level=10, parallels=1)

        assert uniform["margin"] == pytest.approx(single["margin"], abs=0.01)

    def test_materials_all_lines_sums_by_type(self, temp_db):
        """`materials_all_lines` = 各线单轮量按 type_id 求和。"""
        one = self._metrics(temp_db, self._fresh(), line_levels=[(5, 0), (5, 0)])
        two = self._metrics(temp_db, self._fresh(), line_levels=[(0, 0), (5, 0)])

        by_one = {m["type_id"]: m["qty"] for m in one["materials_all_lines"]}
        by_two = {m["type_id"]: m["qty"] for m in two["materials_all_lines"]}
        assert by_two[1001] > by_one[1001]  # ME0 那条线更费料


class TestTotalMetricsWholeBatchMaterialCost:
    """`calculate_total_metrics` 的材料口径 —— **逐线（逐作业）**整批取整 + 增量式利润。

    背景：旧口径是 `单轮材料成本 × 总倍数`，而单轮材料成本是**逐轮取整**的
    （`ceil(基础量 × 0.9)`），乘上轮数后对基础量 ≥2 的材料系统性多要货。
    真实一单：基础量 22、ME10、**一个作业 2510 轮**（runs=2510 / parallels=1）→
    旧 50,200 / 新 49,698，用户仓库正是 49,698，于是「材料刚好够」被误判成
    「缺 502」（实机 `material_short` 记的就是这个 502）。

    ⚠️ 并行线是**多个独立作业**（一条线一张蓝图）：`runs=502/parallels=5` 是
    5 个各 502 轮的作业，逐线各自取整 = `ceil(22×502×0.9)=9940` × 5 = **49,700**，
    不能拿 49,698 当这个组合的答案（见 `test_parallel_lines_round_per_job`）。
    """

    _PRICE = 87.0

    @classmethod
    def _per_run(cls, profit_per_run: float = 1000.0, revenue_per_run: float = 20000.0) -> dict:
        return {
            "profit_per_run": profit_per_run,
            "revenue_per_run": revenue_per_run,
            "hours_per_run": 1.0,
            "breakdown": {"material_cost": 20 * cls._PRICE, "bp_me": 10, "structure_mat_saving": 1.0},
            "materials": [{"type_id": 16672, "base_qty": 22, "wastefactor": 10, "qty": 20, "unit_price": cls._PRICE}],
        }

    def test_material_cost_is_the_whole_batch_number(self):
        total = ScoringService.calculate_total_metrics(self._per_run(), runs=2510, parallels=1)
        assert total["total_material_cost"] == 49_698 * self._PRICE

    def test_parallel_lines_round_per_job(self):
        """问题 A 回归：并行线各自取整再求和，不能把 runs×parallels 当一个作业。

        `runs=502/parallels=5`：整批口径会得 49,698，逐线口径是 9940×5 = **49,700**。
        真实计划 477 同型：6 线 ME3 聚变推进器整批 175 / 逐线 30×6=180（采购少买 5 →
        逐条启动第 6 条误报缺料 25/30）。
        """
        total = ScoringService.calculate_total_metrics(self._per_run(), runs=502, parallels=5)
        assert total["total_material_cost"] == 49_700 * self._PRICE
        assert [m["total_qty"] for m in total["materials"]] == [49_700]

    def test_profit_moves_only_by_the_material_saving(self):
        """增量式重算：只把材料省下的部分加回利润，其余成本项（含 research_cost）原样保留。

        防的是「自己拼 `total_cost = 材料 + 费用`」那种写法 —— `fees_per_run` 里**没有**
        research_cost（它在 `domain/scoring.py:165` 才加进 total_cost），拼出来会让
        T2/T3（拷贝/发明）计划的利润虚高 `research_cost × 倍数`。
        """
        total = ScoringService.calculate_total_metrics(self._per_run(), runs=2510, parallels=1)
        saving = 20 * self._PRICE * 2510 - 49_698 * self._PRICE
        assert saving > 0, "这条用例得有判别力：整批口径必须比逐轮口径少要"
        assert total["total_profit"] == pytest.approx(1000.0 * 2510 + saving, abs=0.01)

    def test_runs_one_is_unchanged(self):
        """只有一次作业时口径不变 —— 小批量计划不该被这次改动影响。"""
        total = ScoringService.calculate_total_metrics(self._per_run(), runs=1, parallels=1)
        assert total["total_material_cost"] == 20 * self._PRICE

    def test_single_unit_materials_keep_the_exemption(self):
        """单件材料（基础量 ≤1）保持豁免 ME：100 次作业就是 100 个，不是 90。"""
        per_run = self._per_run()
        per_run["breakdown"]["material_cost"] = 1 * 50.0
        per_run["materials"] = [{"type_id": 34, "base_qty": 1, "wastefactor": 10, "qty": 1, "unit_price": 50.0}]
        total = ScoringService.calculate_total_metrics(per_run, runs=100, parallels=1)
        assert total["total_material_cost"] == 100 * 50.0

    def test_margin_is_rescaled_with_the_new_cost(self):
        """利润率必须跟着新口径重算 —— 材料不再线性，沿用单轮 margin 会与利润对不上。"""
        total = ScoringService.calculate_total_metrics(self._per_run(), runs=2510, parallels=1)
        cost = 20000.0 * 2510 - total["total_profit"]
        assert total["total_margin_pct"] == pytest.approx(total["total_profit"] / cost * 100, abs=0.01)


# ── Merged from test_phase0_market_scoring.py ──


class _StubPrices:
    def __init__(self, prices: dict[tuple[int, str], float], volume: int = 0, sci: float = 0.05):
        self._prices = prices
        self._volume = volume
        self._sci = sci

    def get_price(self, type_id: int, price_type: str, hub: str | None = None) -> float | None:
        return self._prices.get((type_id, price_type))

    def get_volume(self, type_id: int, vol_type: str = "total", hub: str | None = None) -> int:
        return self._volume

    def get_system_cost_index(self, system_id: int | None, activity: str = "manufacturing", hub: str = "Jita") -> float:
        return self._sci

    def get_adjusted_price(self, type_id: int) -> float | None:
        return self._prices.get((type_id, "adjusted"))


class _FakeConnMgr:
    def __init__(self, mkt_conn: sqlite3.Connection, ref_conn: sqlite3.Connection | None = None):
        self._conns = {"mkt": mkt_conn}
        if ref_conn is not None:
            self._conns["ref"] = ref_conn

    @contextmanager
    def connect(self, *names: str):
        yield self._conns[names[0]]


def test_4_p0_1_trade_cross_hub_uses_sell_rate_and_no_negative_relist():
    char_cfg = {
        "skills": {BROKER_RELATIONS: 0},
        "market": {
            "jita": {"faction_standing": 10.0, "corp_standing": 10.0},
            "amarr": {"faction_standing": 0.0, "corp_standing": 0.0},
        },
    }
    prices = _StubPrices({}, volume=1000)
    res = calc_trade_score(
        type_id=34,
        buy_price=100.0,
        sell_price=200.0,
        volume_m3=1.0,
        prices=prices,
        char_config=char_cfg,
        buy_hub="Jita",
        sell_hub="Amarr",
        quantity=10,
    )
    skills = char_cfg["skills"]
    buy_rate = calc_broker_rate(skills, char_cfg["market"]["jita"])
    sell_rate = calc_broker_rate(skills, char_cfg["market"]["amarr"])
    relist_disc = calc_relist_discount(skills)
    tax_rate = calc_sales_tax_rate(skills)

    expected_sell = (
        2000.0
        - 2000.0 * (sell_rate / 100.0)
        - calc_relist_fee(2000.0, 1000.0, sell_rate, relist_disc)
        - 2000.0 * (tax_rate / 100.0)
    )
    assert buy_rate != sell_rate
    assert res["sell_revenue"] == pytest.approx(round(expected_sell, 2))

    inverted = calc_trade_score(
        type_id=34,
        buy_price=200.0,
        sell_price=100.0,
        volume_m3=1.0,
        prices=prices,
        char_config=char_cfg,
        buy_hub="Jita",
        sell_hub="Amarr",
        quantity=10,
    )
    expected_inv_sell = (
        1000.0
        - 1000.0 * (sell_rate / 100.0)
        - calc_relist_fee(1000.0, 0.0, sell_rate, relist_disc)
        - 1000.0 * (tax_rate / 100.0)
    )
    assert inverted["sell_revenue"] == pytest.approx(round(expected_inv_sell, 2))


def test_4_p0_2_reaction_uses_positive_structure_mult_job_fees_and_mat_mult():
    prices = _StubPrices({(1001, "sell"): 1000.0}, volume=5000, sci=0.10)
    res = calc_reaction_score(
        product_type_id=2001,
        prod_qty=10,
        base_time=3600,
        prod_price=5000.0,
        materials=((1001, "MatA", 10),),
        prices=prices,
        char_config={},
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        system_id=30000142,
        structure_cost_mult=0.95,
        facility_tax_pct=2.0,
        mat_price_mult=1.5,
    )
    expected_fees = calc_job_cost_fees(
        eiv=10000.0,
        sci=0.10,
        structure_mult=0.95,
        facility_tax=0.02,
    )
    assert res["breakdown"]["material_cost"] == pytest.approx(15000.0)
    assert res["breakdown"]["reaction_install_fee"] == pytest.approx(expected_fees["total_fee"])
    assert res["breakdown"]["structure_cost_mult"] == pytest.approx(0.95)
    assert res["make_cost_per_unit"] == pytest.approx(round((15000.0 + expected_fees["total_fee"]) / 10, 2))


def test_4_p0_3_research_costs_fingerprint_o1():
    big_costs = {tid: float(tid) * 1.5 for tid in range(1, 200)}
    fp = _research_costs_fingerprint(big_costs, 42)
    assert fp == "63.0"
    assert _research_costs_fingerprint(None, 42) == ""


def test_4_p0_4_market_index_splits_region_and_plex_anchors():
    mkt = sqlite3.connect(":memory:")
    mkt.execute(
        "CREATE TABLE price_history ("
        "type_id INTEGER, region_id INTEGER, date TEXT, average REAL, volume INTEGER, "
        "PRIMARY KEY (type_id, region_id, date))"
    )
    mkt.execute("CREATE TABLE global_price_daily (type_id INTEGER, date TEXT, average_price REAL)")
    mkt.execute(mis.MARKET_INDEX_DDL)

    ref = sqlite3.connect(":memory:")
    ref.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, market_group_id INTEGER, zh_name TEXT, en_name TEXT)")

    base = date(2026, 10, 1)
    mineral_ids = sorted(mis.MPI_TYPES)
    for d_off in range(10):
        day = (base + timedelta(days=d_off)).isoformat()
        for tid in mineral_ids:
            mkt.execute(
                "INSERT INTO price_history VALUES (?, ?, ?, ?, ?)", (tid, mis.JITA_RID, day, 10.0 + d_off, 1000)
            )
            if d_off == 0:
                ref.execute("INSERT INTO item VALUES (?, ?, ?, ?)", (tid, 1857, f"M{tid}", f"M{tid}"))
        mkt.execute("INSERT INTO global_price_daily VALUES (?, ?, ?)", (mis.PLEX_TYPE_ID, day, 5_000_000.0 + d_off))

    partial_day = (base + timedelta(days=10)).isoformat()
    mkt.execute(
        "INSERT INTO price_history VALUES (?, ?, ?, ?, ?)", (mineral_ids[0], mis.JITA_RID, partial_day, 99.0, 10)
    )
    mkt.execute("INSERT INTO global_price_daily VALUES (?, ?, ?)", (mis.PLEX_TYPE_ID, partial_day, 5_100_000.0))

    conn_mgr = _FakeConnMgr(mkt, ref)
    series = mis.get_index_series(["mpi", "plex"], region_id=mis.JITA_RID, _db=conn_mgr)
    by_key = {item["key"]: item["points"] for item in series}
    expected_region_end = (base + timedelta(days=9)).isoformat()

    assert by_key["mpi"][-1]["date"] == expected_region_end
    assert by_key["plex"][-1]["date"] == partial_day
    max_mpi_mat = mkt.execute(
        "SELECT MAX(date) FROM market_index_daily WHERE type_id = ? AND region_id = ?",
        (mis.INDEX_TYPE_IDS["mpi"], mis.JITA_RID),
    ).fetchone()[0]
    assert max_mpi_mat == expected_region_end


def test_4_p0_5_zero_volume_populates_metrics_with_zero_score():
    prices = _StubPrices({(100, "sell"): 10.0, (100, "adjusted"): 10.0}, volume=0, sci=0.01)
    recipe = BlueprintRecipe(
        product_type_id=200,
        blueprint_type_id=201,
        prod_qty=1,
        base_time=3600,
        materials=(Material(type_id=100, name="Tritanium", base_qty=10, wastefactor=10),),
    )
    mfg = calc_manufacturing_score(
        recipe=recipe,
        prod_price=5000.0,
        prices=prices,
        research_cost=0.0,
        char_config={},
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        bp_me=0,
        bp_te=0,
        system_id=30000142,
        structure_bonus=0.0,
        structure_time_mod=1.0,
        structure_mat_saving=1.0,
        facility_tax_pct=0.0,
        is_alpha=False,
    )
    assert mfg["score"] == 0.0
    assert mfg["profit_per_run"] > 0
    assert mfg["hours_per_run"] > 0
    assert mfg["cost_per_unit"] > 0
    assert mfg["breakdown"]["revenue"] == 5000.0

    trade = calc_trade_score(
        type_id=200,
        buy_price=100.0,
        sell_price=500.0,
        volume_m3=2.0,
        prices=prices,
        char_config={},
        buy_hub="Jita",
        sell_hub="Jita",
        quantity=10,
    )
    assert trade["score"] == 0.0
    assert trade["gross_profit"] > 0
    assert trade["buy_cost"] > 0
    assert trade["profit_per_m3"] > 0

    rxn = calc_reaction_score(
        product_type_id=200,
        prod_qty=1,
        base_time=3600,
        prod_price=5000.0,
        materials=((100, "Tritanium", 10),),
        prices=prices,
        char_config={},
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        system_id=30000142,
    )
    assert rxn["score"] == 0.0
    assert rxn["profit_per_run"] > 0
    assert rxn["hours_per_run"] > 0
    assert rxn["breakdown"]["revenue"] == 5000.0


def test_3_p0_2_te_research_converts_pct_to_0_10_levels():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE blueprint_materials (blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER)"
    )
    conn.execute(
        "CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER, max_production_limit INTEGER)"
    )
    conn.execute(
        "CREATE TABLE blueprint_skills (blueprint_type_id INTEGER, activity TEXT, skill_type_id INTEGER, level INTEGER)"
    )
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT)")
    conn.execute("CREATE TABLE market_prices (type_id INTEGER, sell_price REAL, buy_price REAL)")
    conn.execute(
        "CREATE TABLE user_hangars (id INTEGER PRIMARY KEY, solar_system_id INTEGER, facility_type TEXT, rig_1 TEXT, rig_2 TEXT, rig_3 TEXT, facility_tax REAL)"
    )
    conn.execute("INSERT INTO blueprint_activities VALUES (998, ?, 1000, 10)", (ACTIVITY_RESEARCH_TE,))

    class _FakeDb:
        @contextmanager
        def connect(self, *names: str):
            yield conn

    class _FakeContainer:
        db = _FakeDb()

        def scoring_service(self):
            return ScoringService(self.db, None)

    with (
        patch("core.container.get_container", return_value=_FakeContainer()),
        patch(
            "services.industry.hangar_industry_config.resolve_hangar_industry_config",
            return_value={
                "structure_cost_mult": 1.0,
                "structure_time_mod": 1.0,
                "structure_mat_saving": 1.0,
                "facility_tax": 0.0,
            },
        ),
        patch("services.market.scoring_service.get_system_cost_index", return_value=0.05),
        patch("services.market.scoring_service.get_price", return_value=0.0),
    ):
        metrics = ScoringService.calculate_plan_metrics(
            {
                "product_type_id": 999,
                "blueprint_type_id": 998,
                "activity": ACTIVITY_RESEARCH_TE,
                "runs": 20,
                "parallels": 1,
                "te_level": 10,
                "solar_system_id": 30000142,
            },
            {},
        )
    assert metrics["breakdown"]["target_level"] == 10
    assert metrics["breakdown"]["current_level"] == 5
    assert metrics["calculated_time"] == round(research_level_time_seconds(1000, target_level=10, current_level=5))
