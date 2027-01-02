"""评分编排门面。

职责：开连接 → 取蓝图/材料/名称/价格 → 组装输入 → 调 domain 纯函数 → 写缓存。

数据访问经 `services.market.scoring_service` 模块级函数（`_ss.get_price` 等）在调用时解析，
以保留测试对这些符号的 patch 语义（`@patch("services.market.scoring_service.get_price")`）。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from core.constants import TRADE_HUB_IDS
from core.logger import log
from domain.formulas import BP_TIME_SKILL_TYPE_IDS
from domain.scoring import BlueprintRecipe, Material
from domain.scoring import calc_manufacturing_score as _pure_calc
from domain.scoring import calc_reaction_score as _pure_reaction
from domain.scoring import calc_trade_score as _pure_trade
from repositories.market_repository import MarketRepository
from services.infra.name_resolver import resolve_item_name
from services.storage.blueprint_reader import get_blueprint_materials, get_blueprint_products


def _cache_key(type_id: int, mode: str, hub: str, char_name: str) -> str:
    """生成评分缓存键。"""
    return f"{type_id}|{mode}|{hub}|{char_name}"


class _DbPriceProvider:
    """PriceProvider 适配 — 委托给 scoring_service 模块级定价函数（可被测试 patch）。

    ``preloaded``：本物品材料的一次性批量预取结果，键为 ``(type_id, "buy"/"sell"/"adjusted")``。
    只装「一次查询就能确定」的键，查不到的一律回落模块级单条函数 —— 跨区域降级、
    无价格、旧库缺列等语义全部保持原样。
    """

    def __init__(self, db, preloaded: dict[tuple[int, str], float | None] | None = None):
        self._db = db
        self._preloaded = preloaded or {}

    def get_price(self, type_id: int, price_type: str, hub: str | None = None) -> float | None:
        hit = self._preloaded.get((type_id, price_type))
        if hit is not None:
            return hit
        return MarketRepository(self._db).get_price(type_id, price_type, hub)

    def get_volume(self, type_id: int, vol_type: str = "total", hub: str | None = None) -> int:
        return MarketRepository(self._db).get_volume(type_id, vol_type, hub)

    def get_system_cost_index(self, system_id: int | None, activity: str = "manufacturing", hub: str = "Jita") -> float:
        return MarketRepository(self._db).get_system_cost_index(system_id, activity, hub=hub)

    def get_adjusted_price(self, type_id: int) -> float | None:
        if (type_id, "adjusted") in self._preloaded:
            value = self._preloaded[(type_id, "adjusted")]
            return float(value) if value is not None else None
        return MarketRepository(self._db).get_adjusted_price(type_id)


def _research_cost_for_item(db, type_id: int, *, solar_system_id: int | None = None) -> float:
    """按 type_id + 设施星系计算研究成本（无反向依赖 scoring_service）。"""
    try:
        from services.industry.research_calculator import research_cost_for_item

        with db.connect("bp") as conn:
            cost = research_cost_for_item(conn, type_id, solar_system_id=solar_system_id)
        return float(cost) if cost is not None else 0.0
    except Exception:
        log.warning("研究成本计算失败，按 0 处理: type_id=%s", type_id, exc_info=True)
        return 0.0


def _preload_material_prices(
    db, mat_ids: list[int], price_type: str, hub: str | None
) -> dict[tuple[int, str], float | None]:
    """一次 IN 查询预取材料价格与 adjusted price（EIV）。

    逐材料取价会让批量重算变成每件约 10 次 SQL（实测 4797 件 / 118,149 次 / 30 秒）。
    两条路径的「权威性」不同，必须分别对待：

    - **价格**：只装命中 hub 区域的。查不到的不装 —— 单条查询还有「跨区域降级」，
      这里装 None 会把降级路径掐掉。
    - **EIV（adjusted price）**：只要列存在，**每个 type 都装**（缺失装 None）。
      否则材料普遍 adjusted_price=0 时会「批量查不到 → 回落单条 → 单条也说没有」，
      等于白查一遍（实测这条占了 4.0 次/件）。旧库没有该列时批量返回 None，
      整体回落单条路径，保留旧库的 sell_price 回退。
    """
    ids = [t for t in dict.fromkeys(mat_ids) if t]
    if not ids:
        return {}
    repo = MarketRepository(db)
    out: dict[tuple[int, str], float | None] = {}
    if hub and price_type in ("buy", "sell"):
        rid = TRADE_HUB_IDS.get(hub, TRADE_HUB_IDS["Jita"])
        for tid, price in repo.get_prices_by_region(ids, rid, price_type).items():
            out[(tid, price_type)] = price
    adjusted = repo.get_adjusted_prices(ids)
    if adjusted is not None:
        for tid in ids:
            out[(tid, "adjusted")] = adjusted.get(tid)
    return out


def _char_config_fingerprint(char_config: dict | None) -> str:
    """生成角色配置的稳定摘要，用于缓存 key，避免角色配置变更后命中旧评分。"""
    if not char_config:
        return "default"
    try:
        raw = json.dumps(char_config, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]
    except Exception:
        # 吞的是 json 序列化异常：指纹退化为 unknown 只会多算一次，不影响结果
        log.warning("角色配置指纹序列化失败，使用 unknown", exc_info=True)
        return "unknown"


def _research_costs_fingerprint(
    research_costs: dict[int, float | None] | None,
    type_id: int | None = None,
) -> str:
    """研究成本覆盖值的缓存指纹（必须进 cache key）。

    同一 product/me/te 的两条计划可能绑定不同 BPC（各自 cost_per_run 不同）——
    不把覆盖值写进 key 就会互相串缓存，利润数字跟着上一档计划走。
    仅编码当前 type_id 对应值，避免批量评分时 O(N^2) 字符串拼接。
    """
    if research_costs is None:
        return ""
    if type_id is not None:
        return str(round(float(research_costs.get(type_id) or 0.0), 4))
    return ",".join(f"{tid}:{round(float(value or 0.0), 4)}" for tid, value in sorted(research_costs.items()))


def calc_manufacturing_score(
    db,
    cache,
    *,
    type_id: int,
    char_config: dict | None,
    mat_source_hub: str,
    sell_hub: str,
    facility_tax_pct: float,
    price_type_mat: str,
    price_type_prod: str,
    bp_me: int,
    bp_te: int,
    system_id: int | None,
    structure_bonus: float,
    structure_time_mod: float,
    structure_mat_saving: float,
    is_alpha: bool,
    mat_price_mult: float = 1.0,
    prod_price_mult: float = 1.0,
    research_costs: dict[int, float | None] | None = None,
) -> dict[str, Any]:
    """制造评分用例：编排 DB 读取 + 领域纯函数 + 缓存。

    ``mat_price_mult`` / ``prod_price_mult``：工具栏「材料/成品倍率」。两者都是本函数的
    入参，**必须进 cache_key** —— 否则改倍率后会命中上一档缓存，复现「数字不动」的陈旧值缺陷。

    ``research_costs``：整批一次算好的 ``{type_id: 研究成本}``（见
    ``research_calculator.research_costs_batch``）。批量调用方传入可省掉每件重跑
    拷贝/发明查询 —— 实测这条占批量耗时 93%。None → 按件现算（单件路径不变）。
    传入值必须用**同一个 solar_system_id** 算出来，否则与逐件口径不一致。
    """
    char_name = (char_config.get("name") or char_config.get("char_name") or "default") if char_config else "default"
    # 非正数回落到 1.0（settings.json 可手改，不能信）
    mat_price_mult = mat_price_mult if mat_price_mult and mat_price_mult > 0 else 1.0
    prod_price_mult = prod_price_mult if prod_price_mult and prod_price_mult > 0 else 1.0
    cache_k = _cache_key(
        type_id,
        f"mfg|{mat_source_hub}|{sell_hub}|{bp_me}|{bp_te}|{price_type_mat}|{price_type_prod}|{system_id or ''}"
        f"|{structure_bonus}|{structure_time_mod}|{structure_mat_saving}|{facility_tax_pct}|{int(is_alpha)}"
        f"|{round(mat_price_mult, 4)}|{round(prod_price_mult, 4)}"
        f"|rc={_research_costs_fingerprint(research_costs, type_id)}"
        f"|{_char_config_fingerprint(char_config)}",
        "hub",
        char_name,
    )
    cached = cache.get(cache_k) if cache else None
    if cached is not None:
        return dict(cached)

    result: dict[str, Any] = {
        "score": 0.0,
        "profit_per_run": 0.0,
        "margin_pct": 0.0,
        "isk_per_hour": 0.0,
        "cost_per_unit": 0.0,
        "revenue_per_unit": 0.0,
        "hours_per_run": 0.0,
        "status": "",
        "breakdown": {},
    }

    with db.connect("ref", "mkt", "bp") as conn:
        # 走统一入口：同一产物挂测试蓝图与真实蓝图时（碳化钨 16672 即如此）必须取真实蓝图。
        # 连接已带 ref，`get_blueprint_products` 才有 item 表可用来排除测试蓝图。
        bp_row = get_blueprint_products(conn, type_id, "manufacturing")
        if not bp_row:
            result["status"] = "no_blueprint"
            return result

        bp_id, prod_qty, base_time = bp_row
        prod_qty = prod_qty or 1

        prod_price = MarketRepository(db).get_price(type_id, price_type_prod, sell_hub)
        if not prod_price:
            result["status"] = "no_price"
            return result
        prod_price *= prod_price_mult  # 成品倍率：与材料倍率对称，作用于成品单价

        # 用 blueprint_reader 获取材料（含 wastefactor）
        mat_rows = get_blueprint_materials(conn, bp_id)
        if not mat_rows:
            result["status"] = "no_materials"
            return result

        from services.infra.name_resolver import resolve_item_names_batch

        mat_name_map = resolve_item_names_batch(conn, [mat_id for mat_id, _qty, _wf in mat_rows])
        materials = tuple(
            Material(
                type_id=mat_id,
                name=mat_name_map.get(mat_id) or str(mat_id),
                base_qty=mat_qty,
                wastefactor=wastefactor,
            )
            for mat_id, mat_qty, wastefactor in mat_rows
        )

        # 材料价格一次批量预取：逐材料取价/取 EIV 是批量重算的主要开销（实测每件约 9.6 次 SQL）
        preloaded = _preload_material_prices(
            db, [mat_id for mat_id, _qty, _wf in mat_rows], price_type_mat, mat_source_hub
        )

        recipe = BlueprintRecipe(
            product_type_id=type_id,
            blueprint_type_id=bp_id,
            prod_qty=prod_qty,
            base_time=base_time,
            materials=materials,
        )
        prices = _DbPriceProvider(db, preloaded)
        # 该蓝图制造活动所需技能名 → 供 domain 按角色等级算「每级 -1% 生产时间」。
        # **只取带 SDE 属性 `1982 manufactureTimePerLevel` 的技能**（见 domain.formulas.
        # BP_TIME_SKILL_TYPE_IDS）：3380/3388 的减免已在 calc_production_time 的 skill_mod
        # 里计过，若把「蓝图要求的全部技能」都乘进去会二次计入（真实 8/8 计划偏短 5~11%）。
        _time_skill_ids = sorted(BP_TIME_SKILL_TYPE_IDS)
        _ph = ",".join("?" * len(_time_skill_ids))
        bp_required_skills = tuple(
            row[0]
            for row in conn.execute(
                "SELECT COALESCE(i.zh_name, i.en_name, CAST(bs.skill_type_id AS TEXT)) "
                "FROM blueprint_skills bs LEFT JOIN item i ON i.type_id = bs.skill_type_id "
                f"WHERE bs.blueprint_type_id = ? AND bs.activity = 'manufacturing' "
                f"AND bs.skill_type_id IN ({_ph})",
                (bp_id, *_time_skill_ids),
            ).fetchall()
        )
        research_cost = (
            (research_costs.get(type_id) or 0.0)
            if research_costs is not None
            else _research_cost_for_item(db, type_id, solar_system_id=system_id)
        )

        result = _pure_calc(
            recipe=recipe,
            prod_price=prod_price,
            prices=prices,
            research_cost=research_cost,
            char_config=char_config,
            mat_source_hub=mat_source_hub,
            sell_hub=sell_hub,
            price_type_mat=price_type_mat,
            bp_me=bp_me,
            bp_te=bp_te,
            system_id=system_id,
            structure_bonus=structure_bonus,
            structure_time_mod=structure_time_mod,
            structure_mat_saving=structure_mat_saving,
            facility_tax_pct=facility_tax_pct,
            is_alpha=is_alpha,
            mat_price_mult=mat_price_mult,
            bp_required_skills=bp_required_skills,
        )

    # 写入缓存（仅缓存成功结果，失败状态不缓存）
    score_val = result["score"]
    if isinstance(score_val, int | float) and score_val > 0 and cache is not None:
        cache.set(cache_k, dict(result))
    return result


def calc_trade_score(
    db,
    cache,
    *,
    type_id: int,
    buy_hub: str,
    sell_hub: str,
    buy_price_type: str,
    sell_price_type: str,
    char_config: dict | None,
    quantity: int,
) -> dict[str, Any]:
    """贸易评分用例：编排 DB 读取 + 领域纯函数 + 缓存。"""
    char_name = (char_config.get("name") or char_config.get("char_name") or "default") if char_config else "default"
    cache_k = _cache_key(
        type_id,
        f"trade|{buy_hub}|{sell_hub}|{buy_price_type}|{sell_price_type}|{quantity}"
        f"|{_char_config_fingerprint(char_config)}",
        "hub",
        char_name,
    )
    cached = cache.get(cache_k) if cache else None
    if cached is not None:
        return dict(cached)

    result: dict[str, Any] = {
        "score": 0.0,
        "buy_cost": 0.0,
        "sell_revenue": 0.0,
        "gross_profit": 0.0,
        "margin_pct": 0.0,
        "profit_per_m3": 0.0,
        "status": "",
    }

    buy_price = MarketRepository(db).get_price(type_id, buy_price_type, buy_hub)
    sell_price = MarketRepository(db).get_price(type_id, sell_price_type, sell_hub)
    if not buy_price or not sell_price:
        result["status"] = "no_price"
        return result

    with db.connect("ref") as conn:
        c = conn.cursor()
        c.execute("SELECT volume FROM item WHERE type_id = ?", (type_id,))
        row = c.fetchone()
        volume_m3 = row[0] or 1.0 if row else 1.0

    result = _pure_trade(
        type_id=type_id,
        buy_price=buy_price,
        sell_price=sell_price,
        volume_m3=volume_m3,
        prices=_DbPriceProvider(db),
        char_config=char_config,
        buy_hub=buy_hub,
        sell_hub=sell_hub,
        quantity=quantity,
    )

    # 写入缓存（仅缓存成功结果）
    score_val = result["score"]
    if isinstance(score_val, int | float) and score_val > 0 and cache is not None:
        cache.set(cache_k, dict(result))
    return result


def calc_reaction_score(
    db,
    *,
    type_id: int,
    char_config: dict | None,
    mat_source_hub: str,
    sell_hub: str,
    facility_tax_pct: float,
    price_type_mat: str,
    price_type_prod: str,
    system_id: int | None,
    structure_bonus: float = 0.0,
    structure_cost_mult: float | None = None,
    structure_mat_saving: float = 1.0,
    structure_time_mod: float = 1.0,
    mat_price_mult: float = 1.0,
) -> dict[str, Any]:
    """反应评分用例：编排 DB 读取 + 领域纯函数（反应无缓存）。"""
    resolved_structure_mult = (
        max(0.0, float(structure_cost_mult))
        if structure_cost_mult is not None
        else max(0.0, 1.0 + float(structure_bonus or 0.0))
    )
    mat_price_mult = mat_price_mult if mat_price_mult and mat_price_mult > 0 else 1.0
    result: dict[str, Any] = {
        "score": 0.0,
        "profit_per_run": 0.0,
        "margin_pct": 0.0,
        "isk_per_hour": 0.0,
        "cost_per_unit": 0.0,
        "revenue_per_unit": 0.0,
        "hours_per_run": 0.0,
        "status": "",
        "breakdown": {},
    }

    with db.connect("ref", "mkt", "bp") as conn:
        c = conn.cursor()

        # 同上：反应配方也必须优先非测试蓝图（16672 的测试蓝图 45732 是 20/轮、真实 46207 是 10000/轮）
        bp_row = get_blueprint_products(conn, type_id, "reaction")
        if not bp_row:
            result["status"] = "no_blueprint"
            return result

        bp_id, prod_qty, base_time = bp_row
        prod_qty = prod_qty or 1

        prod_price = MarketRepository(db).get_price(type_id, price_type_prod, sell_hub)
        if not prod_price:
            result["status"] = "no_price"
            return result

        c.execute(
            """
            SELECT bm.material_type_id, bm.quantity
            FROM blueprint_materials bm
            WHERE bm.blueprint_type_id = ? AND bm.activity = 'reaction'
            """,
            (bp_id,),
        )
        mat_rows = c.fetchall()
        if not mat_rows:
            result["status"] = "no_materials"
            return result

        materials = tuple((mat_id, resolve_item_name(conn, mat_id), mat_qty) for mat_id, mat_qty in mat_rows)

        system_security: float | None = None
        if system_id:
            try:
                sec_row = conn.execute(
                    "SELECT security FROM solar_system WHERE solar_system_id = ?",
                    (int(system_id),),
                ).fetchone()
                if sec_row and sec_row[0] is not None:
                    system_security = float(sec_row[0])
            except Exception:
                log.debug("查询反应星系安等失败 system_id=%s", system_id, exc_info=True)

        result = _pure_reaction(
            product_type_id=type_id,
            prod_qty=prod_qty,
            base_time=base_time,
            prod_price=prod_price,
            materials=materials,
            prices=_DbPriceProvider(db),
            char_config=char_config,
            mat_source_hub=mat_source_hub,
            sell_hub=sell_hub,
            price_type_mat=price_type_mat,
            system_id=system_id,
            structure_cost_mult=resolved_structure_mult,
            structure_mat_saving=structure_mat_saving,
            structure_time_mod=structure_time_mod,
            facility_tax_pct=facility_tax_pct,
            mat_price_mult=mat_price_mult,
            system_security=system_security,
        )

    return result
