"""
评分服务 — 门面与向后兼容层：缓存、定价查询、ScoringService 委托。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from core.cache import TtlLRUCache
from core.container import get_container
from core.eve_formulas import (
    calc_broker_rate,
    calc_relist_discount,
    calc_sales_tax_rate,
)
from domain.scoring import REACTION_INSTALL_FEE_RATE  # noqa: F401
from repositories.market_repository import MarketRepository
from services.esi.char_config_resolver import DEFAULT_SKILLS, resolve_char_config  # noqa: F401
from services.industry.plan_scoring import (  # noqa: F401
    _batch_materials,
    _hub_to_system_id,
    _sum_materials,
    _unit_cost_with_overrides,
)
from services.industry.research_scoring import (  # noqa: F401
    _empty_plan_metrics,
    _resolve_blueprint_for_product,
    materials_with_names,
)
from services.infra.database_manager import DatabaseManager
from services.infra.name_resolver import resolve_item_name  # noqa: F401
from services.storage.blueprint_reader import (
    get_blueprint_materials,  # noqa: F401
)

if TYPE_CHECKING:
    from services.industry.plan_metrics import SubitemCost


def _default_db() -> DatabaseManager:
    """惰性获取 DatabaseManager。"""
    return get_container().db


def cache_key(type_id: int, mode: str, hub: str, char_name: str) -> str:
    """生成评分缓存键。"""
    return f"{type_id}|{mode}|{hub}|{char_name}"


def invalidate_cache():
    """清空模块级研究成本缓存（价格刷新后调用）。"""
    _clear_research_cost_cache()


def get_price(
    type_id: int,
    price_type: str,
    hub: str | None = None,
    _db: DatabaseManager | None = None,
) -> float | None:
    """从 market_prices 获取指定区域的价格。price_type: 'buy' / 'sell'。"""
    return MarketRepository(_db or _default_db()).get_price(type_id, price_type, hub)


def get_volume(
    type_id: int,
    vol_type: str = "total",
    hub: str | None = None,
    _db: DatabaseManager | None = None,
) -> int:
    """获取指定区域的成交量。vol_type: 'buy' / 'sell' / 'total'。"""
    return MarketRepository(_db or _default_db()).get_volume(type_id, vol_type, hub)


def get_system_cost_index(
    system_id: int | None,
    activity: str = "manufacturing",
    _db: DatabaseManager | None = None,
    hub: str = "Jita",
) -> float:
    """星系的制造成本指数。system_id=None 时从 hub 推断。"""
    return MarketRepository(_db or _default_db()).get_system_cost_index(system_id, activity, hub=hub)


def get_adjusted_price(
    type_id: int,
    _db: DatabaseManager | None = None,
) -> float | None:
    """获取 ESI adjusted price（EIV 计算用）。兜底 None。"""
    return MarketRepository(_db or _default_db()).get_adjusted_price(type_id)


_research_cost_cache = TtlLRUCache(max_size=2000, ttl_seconds=3600)
_RESEARCH_MISS = object()
_SCORING_INSTANCES: list[TtlLRUCache] = []


def _clear_all_scoring_caches(*_args, **_kwargs) -> None:
    """清空研究成本缓存及全部已注册的 ScoringService 实例缓存。"""
    _research_cost_cache.invalidate()
    for cache in list(_SCORING_INSTANCES):
        try:
            cache.invalidate()
        except Exception:
            from core.logger import log

            log.debug("失效 ScoringService 缓存实例失败", exc_info=True)


def _register_scoring_cache(cache: TtlLRUCache | None) -> None:
    if cache is None:
        return
    if cache not in _SCORING_INSTANCES:
        _SCORING_INSTANCES.append(cache)


def _wire_scoring_cache_invalidators() -> None:
    from core.cache_generation import register_cache_invalidator
    from services.infra.event_bus import EVENT_PRICES_UPDATED, get_event_bus

    register_cache_invalidator(_clear_all_scoring_caches)
    get_event_bus().subscribe(EVENT_PRICES_UPDATED, _clear_all_scoring_caches)


_wire_scoring_cache_invalidators()


def _research_cost_cached(_db: DatabaseManager, type_id: int, *, solar_system_id: int | None = None) -> float:
    """按 type_id + 设施星系计算研究成本（拷贝/发明），带进程内缓存；失败返回 0。"""
    key = f"{id(_db)}|{type_id}|{solar_system_id}"
    cached = _research_cost_cache.get(key)
    if cached is not None:
        return 0.0 if cached is _RESEARCH_MISS else float(cached)
    try:
        from services.industry.research_calculator import research_cost_for_item

        with _db.connect("bp") as conn:
            cost = research_cost_for_item(conn, type_id, solar_system_id=solar_system_id)
        if cost is None:
            _research_cost_cache.set(key, _RESEARCH_MISS)
            return 0.0
        _research_cost_cache.set(key, cost)
        return float(cost)
    except Exception:
        from core.logger import log

        log.warning("研究成本计算失败，按 0 处理并缓存 MISS: type_id=%s", type_id, exc_info=True)
        _research_cost_cache.set(key, _RESEARCH_MISS)
        return 0.0


def _clear_research_cost_cache() -> None:
    """清空研究成本缓存（价格刷新时调用）。"""
    _research_cost_cache.invalidate()


class ScoringService:
    """可注入的评分服务门面。"""

    def __init__(self, db: DatabaseManager, cache: TtlLRUCache, char_config: dict | None = None):
        self._db = db
        self._cache = cache
        self._char_config = char_config or {}
        _register_scoring_cache(cache)

    def invalidate_cache(self) -> None:
        """清空评分缓存（价格刷新后调用）。"""
        _clear_research_cost_cache()
        if self._cache:
            self._cache.invalidate()

    def _calc_broker_rate(self, skills: dict, market_data: dict) -> float:
        return calc_broker_rate(skills, market_data)

    def _calc_relist_discount(self, skills: dict) -> float:
        return calc_relist_discount(skills)

    def _calc_sales_tax_rate(self, skills: dict) -> float:
        return calc_sales_tax_rate(skills)

    @staticmethod
    def calculate_total_metrics(
        per_run: dict,
        runs: int = 1,
        parallels: int = 1,
    ) -> dict:
        """将 per-run 评分结果按 runs/parallels 缩放到计划总数值。"""
        from services.industry.plan_scoring import calculate_total_metrics as _impl

        return _impl(per_run, runs, parallels)

    @staticmethod
    def combine_per_line(per_line: list[dict], runs: int = 1) -> tuple[dict, dict]:
        """逐线结果汇总为计划级 (per_run, total)。"""
        from services.industry.plan_scoring import combine_per_line as _impl

        return _impl(per_line, runs)

    @staticmethod
    def _bound_bpc_costs(db, plan_id: int | None) -> list[float]:
        """查询计划绑定 BPC 的每流程成本列表。"""
        from services.industry.plan_scoring import bound_bpc_costs as _impl

        return _impl(db, plan_id)

    @staticmethod
    def calculate_plan_metrics(
        plan_data: dict,
        char_config: dict,
        *,
        mat_hub: str | None = None,
        sell_hub: str | None = None,
        price_type_mat: str | None = None,
        price_type_prod: str | None = None,
        system_id: int | None = None,
        mat_mult: float = 1.0,
        prod_mult: float = 1.0,
    ) -> dict:
        """从一条生产计划数据计算所有派生指标。"""
        from services.industry.plan_scoring import calculate_plan_metrics as _impl

        return _impl(
            plan_data,
            char_config,
            mat_hub=mat_hub,
            sell_hub=sell_hub,
            price_type_mat=price_type_mat,
            price_type_prod=price_type_prod,
            system_id=system_id,
            mat_mult=mat_mult,
            prod_mult=prod_mult,
        )

    @staticmethod
    def _research_skill_levels(conn, blueprint_type_id: int, activity: str, skills: dict) -> tuple[int, int, int, str]:
        """从 blueprint_skills 解析活动技能要求并读取角色等级。"""
        from services.industry.research_scoring import research_skill_levels as _impl

        return _impl(conn, blueprint_type_id, activity, skills)

    @staticmethod
    def _calculate_research_metrics(
        plan_data: dict,
        char_config: dict,
        *,
        activity: str,
        mat_hub: str,
        sell_hub: str,
        price_type_mat: str,
        price_type_prod: str,
        system_id: int | None,
        effective_system_id: int | None,
        structure_cost_mult: float,
        structure_time_mod: float,
        fac_tax: float,
        runs: int,
        parallels: int,
    ) -> dict:
        """拷贝/发明/研究作业的指标编排。"""
        from services.industry.research_scoring import calculate_research_metrics as _impl

        return _impl(
            plan_data,
            char_config,
            activity=activity,
            mat_hub=mat_hub,
            sell_hub=sell_hub,
            price_type_mat=price_type_mat,
            price_type_prod=price_type_prod,
            system_id=system_id,
            effective_system_id=effective_system_id,
            structure_cost_mult=structure_cost_mult,
            structure_time_mod=structure_time_mod,
            fac_tax=fac_tax,
            runs=runs,
            parallels=parallels,
        )

    @staticmethod
    def calculate_personal_margin(
        result: dict,
        inv_map: dict[int, tuple[int, float]],
        runs: int = 1,
        parallels: int = 1,
        cost_overrides: dict[int, SubitemCost] | None = None,
    ) -> float:
        """计算考虑库存成本的个人利润率（%）。实现见 services.industry.plan_metrics。"""
        from services.industry.plan_metrics import calculate_personal_margin as _f

        return _f(result, inv_map, runs, parallels, cost_overrides)

    @staticmethod
    def child_manufacturing_cost(plan: dict, metrics: dict) -> float:
        """一条子项产线的总制造价 = 材料成本 + 制造作业费。实现见 services.industry.plan_metrics。"""
        from services.industry.plan_metrics import child_manufacturing_cost as _f

        return _f(plan, metrics)

    @staticmethod
    def adjust_mother_metrics(
        metrics: dict,
        sub_cost_map: dict[int, SubitemCost],
        total_mult: int,
    ) -> tuple[float, float, float, dict[int, SubitemCost]]:
        """把拆解母项的自制子项按其制造价计入成本。实现见 services.industry.plan_metrics。"""
        from services.industry.plan_metrics import adjust_mother_metrics as _f

        return _f(metrics, sub_cost_map, total_mult)

    def calc_manufacturing_score(
        self,
        type_id: int,
        char_config: dict,
        mat_source_hub: str = "Jita",
        sell_hub: str = "Jita",
        facility_tax_pct: float = 0.0,
        price_type_mat: str = "sell",
        price_type_prod: str = "sell",
        bp_me: int = 0,
        bp_te: int = 0,
        system_id: int | None = None,
        structure_bonus: float = 0.0,
        structure_time_mod: float = 1.0,
        structure_mat_saving: float = 1.0,
        is_alpha: bool = False,
        mat_price_mult: float = 1.0,
        prod_price_mult: float = 1.0,
        research_costs: dict[int, float | None] | None = None,
    ) -> dict:
        """计算制造评分（委托至 services.market.scoring_calc）。"""
        from services.market.scoring_calc import calc_manufacturing_score as _calc

        return _calc(
            self._db,
            self._cache,
            type_id=type_id,
            char_config=char_config,
            mat_source_hub=mat_source_hub,
            sell_hub=sell_hub,
            facility_tax_pct=facility_tax_pct,
            price_type_mat=price_type_mat,
            price_type_prod=price_type_prod,
            bp_me=bp_me,
            bp_te=bp_te,
            system_id=system_id,
            structure_bonus=structure_bonus,
            structure_time_mod=structure_time_mod,
            structure_mat_saving=structure_mat_saving,
            is_alpha=is_alpha,
            mat_price_mult=mat_price_mult,
            prod_price_mult=prod_price_mult,
            research_costs=research_costs,
        )

    def manufacturing_unit_costs(
        self,
        type_ids: list[int] | set[int],
        *,
        mat_hub: str = "Jita",
        price_type_mat: str = "sell",
        mat_mult: float = 1.0,
        char_config: dict | None = None,
        system_id: int | None = None,
        facility_tax_pct: float = 0.0,
        hangar_id: int | None = None,
        cost_overrides: dict[int, float] | None = None,
    ) -> dict[int, float]:
        """批量计算物品的单件自制成本（覆盖制造与反应）。"""
        from services.industry.plan_scoring import manufacturing_unit_costs as _impl

        return _impl(
            self,
            type_ids,
            mat_hub=mat_hub,
            price_type_mat=price_type_mat,
            mat_mult=mat_mult,
            char_config=char_config,
            system_id=system_id,
            facility_tax_pct=facility_tax_pct,
            hangar_id=hangar_id,
            cost_overrides=cost_overrides,
        )

    def _reaction_product_ids(self, type_ids: list[int]) -> set[int]:
        """查询给定 type_ids 中属于反应产物的集合。"""
        from services.industry.plan_scoring import reaction_product_ids as _impl

        return _impl(self._db, type_ids)

    def _best_blueprint_levels(self, type_ids: list[int]) -> dict[int, tuple[int, int]]:
        """查询用户库存中各制造产物对应最佳蓝图的 (ME, TE) 等级。"""
        from services.industry.plan_scoring import best_blueprint_levels as _impl

        return _impl(self._db, type_ids)

    def calc_trade_score(
        self,
        type_id: int,
        buy_hub: str = "Jita",
        sell_hub: str = "Jita",
        buy_price_type: str = "buy",
        sell_price_type: str = "sell",
        char_config: dict | None = None,
        quantity: int = 1,
    ) -> dict:
        """计算贸易评分（委托至 services.market.scoring_calc）。"""
        from services.market.scoring_calc import calc_trade_score as _calc

        return _calc(
            self._db,
            self._cache,
            type_id=type_id,
            buy_hub=buy_hub,
            sell_hub=sell_hub,
            buy_price_type=buy_price_type,
            sell_price_type=sell_price_type,
            char_config=char_config,
            quantity=quantity,
        )

    def calc_reaction_score(
        self,
        type_id: int,
        char_config: dict,
        mat_source_hub: str = "Jita",
        sell_hub: str = "Jita",
        facility_tax_pct: float = 0.0,
        price_type_mat: str = "sell",
        price_type_prod: str = "sell",
        system_id: int | None = None,
        structure_bonus: float = 0.0,
        structure_cost_mult: float | None = None,
        structure_mat_saving: float = 1.0,
        structure_time_mod: float = 1.0,
        mat_price_mult: float = 1.0,
    ) -> dict:
        """计算反应利润评分（委托至 services.market.scoring_calc）。"""
        from services.market.scoring_calc import calc_reaction_score as _calc

        return _calc(
            self._db,
            type_id=type_id,
            char_config=char_config,
            mat_source_hub=mat_source_hub,
            sell_hub=sell_hub,
            facility_tax_pct=facility_tax_pct,
            price_type_mat=price_type_mat,
            price_type_prod=price_type_prod,
            system_id=system_id,
            structure_bonus=structure_bonus,
            structure_cost_mult=structure_cost_mult,
            structure_mat_saving=structure_mat_saving,
            structure_time_mod=structure_time_mod,
            mat_price_mult=mat_price_mult,
        )
