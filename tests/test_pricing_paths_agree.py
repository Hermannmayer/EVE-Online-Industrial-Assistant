"""取价的单一定义处 —— 三条调用路径必须给出相同结果。

**为什么值得一条专门的测试**：取价原先有**两份等价 SQL**（`scoring_service` 的模块级
函数直查 market.db，`MarketRepository` 独立一份）。`pricing_service` 的 docstring
曾写着「**改价需两边同步**」—— 那条注释本身就是缺陷的化石：两边真的漏同步过
（`scoring_service._batch_materials` 的注释记录过一次缓存串值）。

2026-09-17 已把两处合一（`MarketRepository` 是唯一定义处，其余为转发）。
这条测试守的就是**合并后不能又裂开**：任何一边被改动而另一边没跟上，这里立刻红。

用**真实数据库**跑（不是 mock）—— 若只在桩上比对，两边同时被同一桩替换就测不出差异。
"""

from __future__ import annotations

import json
import math
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import pytest

from core import eve_formulas
from domain import contract_analysis as ca
from domain import formulas, scoring
from domain.ports import PriceProvider
from domain.scoring import BlueprintRecipe, Material, calc_manufacturing_score
from repositories.market_repository import MarketRepository
from services.infra import name_resolver
from services.market import contract_service
from services.market.market_movers_service import get_movers
from services.market.price_history import PRICE_HISTORY_DDL
from services.storage import asset_snapshot_service

pytestmark = pytest.mark.fast


def _create_temp_market_db(db_path) -> None:
    """在临时路径创建包含 Jita/Amarr 多星域价格与成交量的 market.db。"""
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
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
            )
            """
        )
        conn.executemany(
            """
            INSERT INTO market_prices
                (type_id, region_id, buy_price, sell_price, adjusted_price, buy_volume, sell_volume)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (34, 10000002, 4.10, 4.55, 4.30, 12000000, 35000000),
                (34, 10000043, 3.95, 4.80, 4.30, 2500000, 6000000),
                (35, 10000002, 11.20, 12.40, 11.80, 800000, 1900000),
            ],
        )


def _create_temp_reference_db(db_path) -> None:
    """在临时路径创建包含 Jita/Amarr SCI 数据的 reference.db。"""
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE industry_system_costs (
                solar_system_id INTEGER,
                activity TEXT,
                cost_index REAL,
                fetch_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (solar_system_id, activity)
            )
            """
        )
        conn.executemany(
            """
            INSERT INTO industry_system_costs (solar_system_id, activity, cost_index)
            VALUES (?, ?, ?)
            """,
            [
                (30000142, "manufacturing", 0.0412),
                (30000142, "researching_time_efficiency", 0.0234),
                (30002187, "manufacturing", 0.0195),
            ],
        )


@pytest.fixture
def paths(tmp_path, monkeypatch):
    """构造临时 market.db + reference.db 并绑定临时 DatabaseManager。"""
    import services.market.scoring_service as ss
    from services.infra.database_manager import DB_PATH_MAP, DatabaseManager
    from services.market.pricing_service import PricingService

    mkt_db = tmp_path / "market.db"
    ref_db = tmp_path / "reference.db"
    _create_temp_market_db(mkt_db)
    _create_temp_reference_db(ref_db)

    monkeypatch.setitem(DB_PATH_MAP, "mkt", str(mkt_db))
    monkeypatch.setitem(DB_PATH_MAP, "ref", str(ref_db))

    db = DatabaseManager()
    monkeypatch.setattr(ss, "_default_db", lambda: db)
    try:
        yield ss, PricingService(db)
    finally:
        db.close_all()


#: 覆盖边界：非法 price_type / 不存在的物品 / 不存在的星系 / hub=None / 未知 hub
_PRICE_CASES = [
    (34, "sell", "Jita"),
    (34, "buy", "Jita"),
    (34, "sell", None),
    (34, "sell", "Amarr"),
    (34, "bogus", "Jita"),  # 非法 price_type → None
    (999999999, "sell", "Jita"),  # 不存在的物品 → None
    (34, "sell", "NotAHub"),  # 未知 hub → 回落 Jita
]

_VOLUME_CASES = [
    (34, "total", "Jita"),
    (34, "buy", "Jita"),
    (34, "sell", "Jita"),
    (34, "total", None),
    (999999999, "total", "Jita"),  # 不存在 → 0
]

_SCI_CASES = [
    (None, "manufacturing", "Jita"),  # system_id=None → 从 hub 推断
    (30000142, "manufacturing", "Jita"),
    (999999, "manufacturing", "Jita"),  # 不存在的星系 → 默认值
    (None, "manufacturing", "Amarr"),
    (None, "manufacturing", "NotAHub"),  # 未知 hub
    (30000142, "researching_time_efficiency", "Jita"),
]


def test_price_paths_agree(paths):
    """两条 get_price 路径必须同值同类型。"""
    ss, ps = paths
    for type_id, price_type, hub in _PRICE_CASES:
        a = ss.get_price(type_id, price_type, hub)
        b = ps.get_price(type_id, price_type, hub)
        assert a == b and type(a) is type(b), f"get_price({type_id}, {price_type!r}, {hub!r}): {a!r} != {b!r}"


def test_volume_paths_agree(paths):
    ss, ps = paths
    for type_id, vol_type, hub in _VOLUME_CASES:
        a = ss.get_volume(type_id, vol_type, hub)
        b = ps.get_volume(type_id, vol_type, hub)
        assert a == b and type(a) is type(b), f"get_volume({type_id}, {vol_type!r}, {hub!r}): {a!r} != {b!r}"


def test_adjusted_price_paths_agree(paths):
    ss, ps = paths
    for type_id in (34, 35, 999999999):
        a = ss.get_adjusted_price(type_id)
        b = ps.get_adjusted_price(type_id)
        assert a == b and type(a) is type(b), f"get_adjusted_price({type_id}): {a!r} != {b!r}"


def test_system_cost_index_paths_agree(paths):
    """SCI 的两条路径同值。

    ⚠️ `scoring_service.get_system_cost_index` 的 **`_db` 在第三位**
    （`(system_id, activity, _db, hub)`，历史签名），而 `PricingService` 的是
    `(system_id, activity, hub)` —— 合并时曾因按位置传参把 hub 传成了 _db，
    直接 `AttributeError`。故此处 scoring 侧**必须用关键字**传 hub。
    """
    ss, ps = paths
    for system_id, activity, hub in _SCI_CASES:
        a = ss.get_system_cost_index(system_id, activity, hub=hub)
        b = ps.get_system_cost_index(system_id, activity, hub)
        assert a == b and type(a) is type(b), f"SCI({system_id}, {activity!r}, {hub!r}): {a!r} != {b!r}"


# ── Merged from test_phase1_data_formulas.py ──


class _SqliteDb:
    """最小真实 SQLite 连接管理器（用于 tmp_path 库测试）。"""

    def __init__(self, paths: dict[str, object]) -> None:
        self._paths = paths

    @contextmanager
    def connect(self, *aliases: str):
        primary = aliases[0]
        conn = sqlite3.connect(str(self._paths[primary]))
        conn.row_factory = sqlite3.Row
        for alias in aliases[1:]:
            if alias in self._paths:
                conn.execute(f"ATTACH DATABASE ? AS {alias}", (str(self._paths[alias]),))
        try:
            yield conn
        finally:
            conn.close()


class _StubPrices(PriceProvider):
    def __init__(self, *, mat_price: float = 10.0, adj_price: float = 10.0, volume: int = 1000) -> None:
        self._mat_price = mat_price
        self._adj_price = adj_price
        self._volume = volume

    def get_price(self, type_id: int, price_type: str, hub: str | None = None) -> float | None:
        return self._mat_price

    def get_volume(self, type_id: int, vol_type: str = "total", hub: str | None = None) -> int:
        return self._volume

    def get_system_cost_index(self, system_id: int | None, activity: str = "manufacturing", hub: str = "Jita") -> float:
        return 0.02

    def get_adjusted_price(self, type_id: int) -> float | None:
        return self._adj_price


def test_formulas_single_source_and_clamping():
    assert formulas.INDUSTRY_SKILL_MULT == eve_formulas.INDUSTRY_SKILL_MULT
    assert formulas.ADV_INDUSTRY_SKILL_MULT == eve_formulas.ADV_INDUSTRY_SKILL_MULT
    assert formulas.TE_MULT_PER_LEVEL == eve_formulas.TE_MULT_PER_LEVEL

    assert eve_formulas.calc_sales_tax_rate({"会计学": 20}) == pytest.approx(7.5 * (1 - 0.11 * 5))
    assert eve_formulas.calc_relist_discount({"高级经纪人关系学": 20}) == 80
    assert eve_formulas.calc_broker_rate({"经纪人关系学": 20}, {}, base_rate=2.0) == 1.0
    assert formulas.calc_production_time(1000, industry_skill=30, adv_industry_skill=30, te_level=100) > 0


def test_market_repository_chunking_nonpositive_and_reliability(tmp_path):
    mkt_path = tmp_path / "mkt.db"
    conn = sqlite3.connect(mkt_path)
    conn.execute(
        "CREATE TABLE market_prices ("
        "type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL, "
        "adjusted_price REAL DEFAULT 0, buy_volume INTEGER DEFAULT 0, sell_volume INTEGER DEFAULT 0)"
    )
    rows = [(tid, 10000002, 100.0, 120.0, 110.0, 1000, 1000) for tid in range(1, 1101)]
    rows.append((9001, 10000002, 0.0, 0.0, 0.0, 0, 0))
    rows.append((9002, 10000002, -5.0, -10.0, 0.0, 100, 100))
    rows.append((9003, 10000002, 0.0, 500.0, 0.0, 0, 10))  # 无买单对手盘 -> 不可信
    conn.executemany("INSERT INTO market_prices VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    conn.close()

    repo = MarketRepository(_SqliteDb({"mkt": mkt_path}))
    tids = list(range(1, 1101))
    snap = repo.get_batch_market_snapshot(tids, 10000002)
    assert len(snap) == 1100
    adj = repo.get_adjusted_prices(tids)
    assert adj is not None and len(adj) == 1100

    assert repo.get_price(9001, "sell", "Jita") is None
    assert repo.get_price(9002, "buy", "Jita") is None
    reliable = repo.get_prices_by_region([1, 9001, 9002, 9003], 10000002, "sell", reliable_only=True)
    assert reliable == {1: 120.0}


def test_name_resolver_double_in_chunking_and_empty_name_fallback():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT)")
    conn.executemany(
        "INSERT INTO item VALUES (?, ?, ?)",
        [(i, f"物品{i}", f"Item{i}") for i in range(1, 601)] + [(9999, "", "")],
    )

    found = name_resolver.search_item_type_ids_batch(conn, [f"物品{i}" for i in range(1, 601)])
    assert len(found) == 600
    assert found["物品550"] == 550

    resolved = name_resolver.resolve_item_names_batch(conn, [1, 9999, 88888])
    assert resolved == {1: "物品1", 9999: "9999", 88888: "88888"}
    conn.close()


def test_contract_analysis_missing_price_and_unpriced_bpc():
    out = ca.auction_metrics({"price": 100.0, "buyout": 0.0}, [{"type_id": 34, "quantity": 1}], {})
    assert out["status"] == ca.STATUS_NO_PRICE
    assert out["price_diff"] is None
    assert out["diff_pct"] is None

    recipe = {"product_type_id": 2000, "output_qty": 1, "materials": [(34, 100)]}
    bp_out = ca.blueprint_exchange_metrics(
        {"price": 500.0},
        [{"type_id": 1000, "quantity": 1, "is_blueprint_copy": True, "runs": 2, "material_efficiency": 0}],
        {2000: 1000.0, 34: 1.0},  # 蓝图 1000 本身无市价，产物与材料有价
        {1000: recipe},
        {1000},
    )
    assert bp_out["manufacturing_profit"] == 1800.0
    assert bp_out["status"] == ca.STATUS_OK
    assert bp_out["price_diff"] == 1300.0


def test_count_tab_handles_missing_contract_issuers(tmp_path, monkeypatch):
    mkt_path = tmp_path / "mkt.db"
    conn = sqlite3.connect(mkt_path)
    conn.execute(
        "CREATE TABLE public_contracts ("
        "contract_id INTEGER PRIMARY KEY, region_id INTEGER, type TEXT, price REAL, "
        "buyout REAL, volume REAL, issuer_id INTEGER, date_expired TEXT)"
    )
    conn.commit()
    conn.close()

    class _Container:
        db = _SqliteDb({"mkt": mkt_path})

    monkeypatch.setattr(contract_service, "get_container", lambda: _Container())
    assert contract_service.count_tab(10000002, "auction", {"issuer": "张三"}) == 0


def test_asset_snapshot_sell_prices_respects_reliability(tmp_path, monkeypatch):
    mkt_path = tmp_path / "mkt.db"
    conn = sqlite3.connect(mkt_path)
    conn.execute(
        "CREATE TABLE market_prices ("
        "type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL, "
        "buy_volume INTEGER, sell_volume INTEGER)"
    )
    conn.executemany(
        "INSERT INTO market_prices VALUES (?, 10000002, ?, ?, ?, ?)",
        [
            (1001, 4.0, 5.0, 1000, 1000),  # 可信
            (1002, 0.0, 99999.0, 0, 1),  # 无买单 -> 不可信
        ],
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(asset_snapshot_service, "_default_db", lambda: _SqliteDb({"mkt": mkt_path}))
    assert asset_snapshot_service._sell_prices({1001, 1002}) == {1001: 5.0}


def test_market_movers_long_window_uses_actual_window_days(temp_db):
    today = date.today()
    with temp_db.connect("mkt") as conn:
        conn.execute(PRICE_HISTORY_DDL)
        for offset in range(40):
            day = (today - timedelta(days=offset)).isoformat()
            avg = 12.0 if offset < 20 else 10.0
            conn.execute(
                "INSERT INTO price_history (type_id, region_id, date, average, highest, lowest, "
                "volume, order_count, fetched_at) VALUES (2001, 10000002, ?, ?, ?, ?, 100, 1, '2026-01-01')",
                (day, avg, avg, avg),
            )
    movers = get_movers(days=20, limit=10, _db=temp_db)
    row = next(r for r in movers if r["typeId"] == 2001)
    assert row["volume"] == pytest.approx(100.0)
    assert row["volume_ratio"] == pytest.approx(1.0)


def test_scoring_guards_zero_prod_qty_and_nonfinite():
    recipe_zero = scoring.BlueprintRecipe(1, 2, prod_qty=0, base_time=100, materials=())
    res_zero = scoring.calc_manufacturing_score(
        recipe=recipe_zero,
        prod_price=100.0,
        prices=_StubPrices(),
        research_cost=0.0,
        char_config=None,
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        bp_me=10,
        bp_te=20,
        system_id=None,
        structure_bonus=0.0,
        structure_time_mod=1.0,
        structure_mat_saving=1.0,
        facility_tax_pct=0.0,
        is_alpha=False,
    )
    assert res_zero["cost_per_unit"] == 0.0
    assert math.isfinite(res_zero["score"])

    recipe_ok = scoring.BlueprintRecipe(1, 2, prod_qty=1, base_time=100, materials=())
    res_nan = scoring.calc_manufacturing_score(
        recipe=recipe_ok,
        prod_price=float("nan"),
        prices=_StubPrices(),
        research_cost=0.0,
        char_config=None,
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        bp_me=10,
        bp_te=20,
        system_id=None,
        structure_bonus=0.0,
        structure_time_mod=1.0,
        structure_mat_saving=1.0,
        facility_tax_pct=0.0,
        is_alpha=False,
    )
    assert res_nan["score"] == 0.0
    assert math.isfinite(res_nan["profit_per_run"])


# ── Merged from test_numeric_fixes_wp2.py ──

# ════════════════════════════════════════════════════════════════
#  01-2 / 01-11 — 制造时长（金标准锚点也在 test_manufacturing_calculator_golden.py）
# ════════════════════════════════════════════════════════════════


def test_bp_time_skill_whitelist_covers_sde_1982_only():
    """01-2：白名单就是 SDE 属性 1982 的 25 个技能 type_id（含突变稳定 -2%）。"""
    from domain.formulas import BP_TIME_SKILL_TYPE_IDS

    assert len(BP_TIME_SKILL_TYPE_IDS) == 25
    # 3380/3388/22242 均不带 1982 —— 绝不能进白名单
    assert not BP_TIME_SKILL_TYPE_IDS & {3380, 3388, 22242}
    assert {11452, 81896} <= BP_TIME_SKILL_TYPE_IDS


def test_missing_skills_do_not_default_to_level_five():
    """01-11：解析器兜底与计算默认值都必须是 0 级，不能默认满级。"""
    from domain.formulas import calc_production_time
    from services.esi.char_config_resolver import DEFAULT_SKILLS

    assert DEFAULT_SKILLS == {}
    assert calc_production_time(3600) == pytest.approx(3600.0)


def test_new_character_template_skills_are_zero():
    """01-11：新用户默认配置里的技能全是 0 级，且键名与 reference.db 一致（英文键已清掉）。"""
    from services.esi.char_config_validator import DEFAULT_CHAR_CONFIG

    skills = DEFAULT_CHAR_CONFIG["characters"]["main"]["skills"]
    assert set(skills.values()) == {0}
    assert not [k for k in skills if k.isascii()]
    # 面板/公式真正会读的键都得在
    assert {"工业理论", "高级工业理论", "会计学", "经纪人关系学", "高级经纪人关系学"} <= set(skills)


# ════════════════════════════════════════════════════════════════
#  01-9 — 计划级时长用未取整秒数
# ════════════════════════════════════════════════════════════════


def test_total_metrics_uses_raw_seconds_not_rounded_hours():
    """01-9：单轮 204 s、2040 轮 → 416,160 s，而不是 round(204/3600,2)=0.06h → 440,640 s。"""
    from services.market.scoring_service import ScoringService

    per_run = {
        "hours_per_run": 0.06,  # domain 展示值（已 round）
        "actual_time_seconds": 204.0,  # 未取整原值
        "profit_per_run": 100.0,
        "revenue_per_run": 200.0,
        "materials": [],
        "breakdown": {"material_cost": 0.0, "bp_me": 0, "structure_mat_saving": 1.0},
    }
    total = ScoringService.calculate_total_metrics(per_run, runs=2040, parallels=1)
    assert total["total_time_seconds"] == pytest.approx(416160.0)
    assert total["total_time_hours"] == pytest.approx(115.6)
    # 旧口径（用 round 后的 0.06h）会得到 440,640 s
    assert total["total_time_seconds"] < 0.06 * 2040 * 3600


def test_combine_per_line_uses_raw_seconds():
    """01-9：逐线汇总同样优先取 actual_time_seconds（取最慢线 × runs）。"""
    from services.market.scoring_service import ScoringService

    per_line = [
        {"hours_per_run": 0.06, "actual_time_seconds": 204.0, "profit_per_run": 10.0},
        {"hours_per_run": 0.06, "actual_time_seconds": 300.0, "profit_per_run": 20.0},
    ]
    _per_run, total = ScoringService.combine_per_line(per_line, runs=2)
    assert total["total_time_seconds"] == pytest.approx(300.0 * 2)
    assert total["total_time_hours"] == pytest.approx(600.0 / 3600, abs=0.01)


# ════════════════════════════════════════════════════════════════
#  01-10 — 技能面板覆盖 + 术语注册
# ════════════════════════════════════════════════════════════════


def test_blueprint_skills_all_fillable_in_panel():
    """01-10：蓝图要求但面板缺失的 31 个技能已补进 ALL_SKILLS。

    以 reference.db 为准做覆盖校验（DB 不存在时 skip，CI 干净检出不会因此红）。
    """
    from core.char_settings_common import ALL_SKILLS
    from core.paths import BP_DB_PATH, REF_DB_PATH

    if not Path(REF_DB_PATH).exists() or not Path(BP_DB_PATH).exists():
        pytest.skip("缺少 reference.db / blueprint.db（干净检出），跳过覆盖校验")
    ref = sqlite3.connect(f"file:{REF_DB_PATH}?mode=ro", uri=True)
    bp = sqlite3.connect(f"file:{BP_DB_PATH}?mode=ro", uri=True)
    try:
        has_item = ref.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='item'").fetchone()
        has_skills = bp.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='blueprint_skills'").fetchone()
        if not has_item or not has_skills:
            pytest.skip("reference.db / blueprint.db 为空库（无 item / blueprint_skills 表），跳过覆盖校验")
        name = dict(ref.execute("SELECT type_id, zh_name FROM item"))
        required = {
            name.get(sid, str(sid))
            for (sid,) in bp.execute(
                "SELECT DISTINCT skill_type_id FROM blueprint_skills WHERE activity='manufacturing'"
            )
        }
    finally:
        ref.close()
        bp.close()
    panel = set(ALL_SKILLS)
    missing = sorted(required - panel)
    assert not missing, f"蓝图要求但面板填不了的技能（{len(missing)} 个）: {missing[:10]}"


def test_new_panel_skills_registered_in_terminology():
    """铁律「术语」：新增面板技能的中文名必须在 data/terminology.json 注册。"""
    from core.char_settings_common import SKILL_CATEGORIES

    term_file = Path(__file__).resolve().parent.parent / "data" / "terminology.json"
    data = json.loads(term_file.read_text(encoding="utf-8"))
    registered = set(data.get("skill_names", {}).values())
    new_categories = {name for name, _icon, _skills in SKILL_CATEGORIES if name in ("蓝图技能", "贸易")}
    assert new_categories == {"蓝图技能", "贸易"}
    for name, _icon, skills in SKILL_CATEGORIES:
        if name not in new_categories:
            continue
        missing = [s for s in skills if s not in registered]
        assert not missing, f"未在 terminology.json 注册: {missing}"


# ════════════════════════════════════════════════════════════════
#  01-15 — Upwell 精炼结构模型
# ════════════════════════════════════════════════════════════════


def test_refining_structure_types_and_cap():
    """01-15：结构类型区分基础产率，上限 90.6%；NPC 路径保持原值。"""
    from core.eve_formulas import calc_refining_yield

    skills = {"提炼学概论": 5, "提炼效率理论": 5}
    assert calc_refining_yield(skills, is_player_facility=True, ore_skill_level=5) == pytest.approx(
        0.50 * 1.055 * 1.15 * 1.10 * 1.10
    )
    assert calc_refining_yield(
        skills, is_player_facility=True, ore_skill_level=5, structure_type="athanor"
    ) == pytest.approx(0.709665)
    assert calc_refining_yield(
        skills, is_player_facility=True, ore_skill_level=5, structure_type="citadel"
    ) == pytest.approx(0.69575)
    # NPC 站：R4/RE0 = 0.5×1.12 = 0.56（不变）
    assert calc_refining_yield({"提炼学概论": 4, "提炼效率理论": 0}) == pytest.approx(0.56)
    # 完美精炼上限 90.6%：用超高基础产率验证封顶（结构/技能/rig 组合本身远达不到）
    perfect = calc_refining_yield(skills, is_player_facility=True, station_base=1.5)
    assert perfect == pytest.approx(0.9063)


# ════════════════════════════════════════════════════════════════
#  01-16 — EIV 单一来源（不混 adjusted 与 sell）
# ════════════════════════════════════════════════════════════════


class _FakePrices:
    def __init__(self, prices: dict[int, float], adjusted: dict[int, float]):
        self._prices = prices
        self._adjusted = adjusted

    def get_price(self, type_id: int, price_type: str, hub: str | None = None) -> float | None:
        return self._prices.get(type_id)

    def get_volume(self, type_id: int, vol_type: str = "total", hub: str | None = None) -> int:
        return 0

    def get_system_cost_index(self, system_id: int | None, activity: str = "manufacturing", hub: str = "Jita") -> float:
        return 0.0

    def get_adjusted_price(self, type_id: int) -> float | None:
        return self._adjusted.get(type_id)


def _score_with_prices(adjusted: dict[int, float]) -> dict:
    recipe = BlueprintRecipe(
        product_type_id=1,
        blueprint_type_id=2,
        prod_qty=1,
        base_time=60,
        materials=(Material(11, "料A", 2, 10), Material(12, "料B", 2, 10)),
    )
    return calc_manufacturing_score(
        recipe=recipe,
        prod_price=1.0,  # 压低售价 → 走负利润分支，但 breakdown 一定存在
        prices=_FakePrices({11: 10.0, 12: 10.0}, adjusted),
        research_cost=0.0,
        char_config={"skills": {}},
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        bp_me=0,
        bp_te=0,
        system_id=None,
        structure_bonus=0.0,
        structure_time_mod=1.0,
        structure_mat_saving=1.0,
        facility_tax_pct=0.0,
        is_alpha=False,
    )


def test_eiv_falls_back_as_a_whole_when_adjusted_missing():
    """01-16：任一材料缺 adjusted_price → 整项用市价 EIV 并标注来源，不混源。"""
    result = _score_with_prices({11: 100.0})  # 料B 没有 adjusted
    breakdown = result["breakdown"]
    assert breakdown["eiv_source"] == "market_fallback"
    # 市价 EIV = 2×10 + 2×10 = 40（不是 2×100 + 2×10 的混源 220）
    assert breakdown["eiv"] == pytest.approx(40.0)


def test_eiv_uses_adjusted_when_all_available():
    result = _score_with_prices({11: 100.0, 12: 50.0})
    breakdown = result["breakdown"]
    assert breakdown["eiv_source"] == "adjusted"
    assert breakdown["eiv"] == pytest.approx(2 * 100.0 + 2 * 50.0)


# ── Merged from test_adversarial_audit_fixes.py (refining scrap & NPC implant) ──


def test_f5_refining_scrap_and_npc_implant_uncapped_at_70():
    from core.eve_formulas import calc_refining_yield
    from core.skill_keys import REPROCESSING, REPROCESSING_EFFICIENCY

    # 非矿废料：满级 Scrapmetal = 55%，不受建筑/改件/安等影响
    assert calc_refining_yield(
        {"scrapmetal_processing": 5},
        is_player_facility=True,
        structure_type="tatara",
        rig_mult=0.03,
        security_mult=0.12,
        is_scrap=True,
    ) == pytest.approx(0.55)
    # NPC 满技能 + 4% 植入体 = 0.50 * 1.15 * 1.10 * 1.10 * 1.04 = 0.72358（不再截断在 0.70）
    npc_full = calc_refining_yield(
        {REPROCESSING: 5, REPROCESSING_EFFICIENCY: 5},
        is_player_facility=False,
        ore_skill_level=5,
        implant_bonus=0.04,
    )
    assert npc_full == pytest.approx(0.50 * 1.15 * 1.10 * 1.10 * 1.04)
