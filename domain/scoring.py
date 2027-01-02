"""制造评分纯函数 — 无 self/无 DB/无 Qt/无缓存，可脱离 SQLite 单测。

与 services/scoring_service.py 的 ScoringService.calc_manufacturing_score 逐字节对齐：
本模块只做纯计算，DB 读取（蓝图/材料/名称/价格/SCI/成交量/研究成本）全部由
application/scoring_facade.py 在调用前完成并注入。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from core.eve_formulas import (
    calc_broker_rate,
    calc_relist_discount,
    calc_relist_fee,
    calc_sales_tax_rate,
)
from core.skill_keys import ADVANCED_INDUSTRY, INDUSTRY, REACTIONS
from domain.formulas import (
    ALPHA_TAX,
    REACTIONS_SKILL_MULT,
    calc_eiv,
    calc_job_cost_fees,
    calc_material_per_run,
    calc_production_time,
)
from domain.ports import PriceProvider


@dataclass(frozen=True)
class Material:
    """单条材料 — 名称已在 application 层解析好，单价由 PriceProvider 提供。"""

    type_id: int
    name: str
    base_qty: int
    wastefactor: int


@dataclass(frozen=True)
class BlueprintRecipe:
    """已从 DB 取出的蓝图 + 材料（名称已解析）。"""

    product_type_id: int
    blueprint_type_id: int
    prod_qty: int
    base_time: int
    materials: tuple[Material, ...]


def _finite(value: float, default: float = 0.0) -> float:
    """非有限浮点（NaN / Inf）回退到默认值，防止污染评分结果。"""
    return value if math.isfinite(value) else default


def calc_manufacturing_score(
    *,
    recipe: BlueprintRecipe,
    prod_price: float,
    prices: PriceProvider,
    research_cost: float,
    char_config: dict | None,
    mat_source_hub: str,
    sell_hub: str,
    price_type_mat: str,
    bp_me: int,
    bp_te: int,
    system_id: int | None,
    structure_bonus: float,
    structure_time_mod: float,
    structure_mat_saving: float,
    facility_tax_pct: float,
    is_alpha: bool,
    mat_price_mult: float = 1.0,
    bp_required_skills: Sequence[str] = (),
    include_relist: bool = True,
) -> dict:
    """纯函数：给定蓝图 + 价格提供者 + 参数，计算制造评分结果 dict。

    输出与重构前 ScoringService.calc_manufacturing_score 完全一致（含逐字段 round）。

    ``mat_price_mult``：材料价格调整系数（工具栏「材料倍率」）。只作用于材料买入价；
    成品价由调用方在取价后自行乘系数（facade 负责），EIV 用的 adjusted_price 不受影响
    —— 那是 CCP 官方估价，与玩家实际买卖价无关。
    """
    result = {
        "score": 0.0,
        "profit_per_run": 0.0,
        "margin_pct": 0.0,
        "isk_per_hour": 0.0,
        "cost_per_unit": 0.0,
        # 个人口径单件自制成本（材料 + 作业费 + 研究费 ÷ 单轮产出，**不含**卖出费用）
        # 与 `output_qty`（单轮产出）配套；`cost_per_unit` 是含市场费用的历史口径，两者并存。
        "make_cost_per_unit": 0.0,
        "output_qty": int(recipe.prod_qty),
        "revenue_per_unit": 0.0,
        "hours_per_run": 0.0,
        "status": "",
        "breakdown": {},
    }
    if recipe.prod_qty <= 0 or not math.isfinite(prod_price):
        return result

    research_cost = _finite(research_cost)
    mat_price_mult = _finite(mat_price_mult, 1.0)
    structure_bonus = _finite(structure_bonus)
    structure_time_mod = _finite(structure_time_mod, 1.0)
    structure_mat_saving = _finite(structure_mat_saving, 1.0)
    facility_tax_pct = _finite(facility_tax_pct)

    # 材料成本计算（使用正确的浪费公式 + ceil 取整）
    total_mat_cost = 0.0
    mat_detail = []
    # EIV 官方口径 = Σ(基础量 × ESI adjusted_price)；若任一材料缺 adjusted_price，
    # **整项**回退到「材料市价 EIV」并在 breakdown 标 eiv_source —— 不允许同一次 EIV
    # 里一部分用 adjusted、一部分用 sell（两个价格体系混在一起不再是官方 EIV）。
    eiv_materials: list[tuple[int, float]] = []
    eiv_market_materials: list[tuple[int, float]] = []
    missing_adjusted = False
    for mat in recipe.materials:
        wastefactor = mat.wastefactor or 10  # 兜底 T1
        raw_mat_price = _finite(prices.get_price(mat.type_id, price_type_mat, mat_source_hub) or 0.0)
        mat_price = _finite(raw_mat_price * mat_price_mult)
        adj_price = prices.get_adjusted_price(mat.type_id)
        if adj_price is None or not math.isfinite(adj_price):
            missing_adjusted = True
            adj_price = 0.0
        # 单件材料(基础量=1)不受ME影响——如T1舰船、矿物、组件等
        # 因为 ceil(1×(100-ME)/100)=1，ME 无法将 1 个减到 0 个
        if mat.base_qty <= 1:
            per_run_qty = mat.base_qty
            is_whole_item = True
        else:
            per_run_qty = calc_material_per_run(mat.base_qty, wastefactor, bp_me, structure_mat_saving)
            is_whole_item = False
        waste_qty = per_run_qty  # 每轮次仅用 per_run_qty（已含 ME 调整）
        if mat_price:
            total_mat_cost += waste_qty * mat_price
        # EIV 基础材料量（ME0 无浪费）：adjusted 与市价两套各自完整，择一使用（不含采购溢价倍率 mat_price_mult）
        eiv_materials.append((mat.base_qty, adj_price))
        eiv_market_materials.append((mat.base_qty, raw_mat_price))
        mat_detail.append(
            {
                "name": mat.name,
                "type_id": mat.type_id,
                "base_qty": mat.base_qty,
                "qty": waste_qty,
                "wastefactor": wastefactor,
                "unit_price": mat_price or 0.0,
                "subtotal": round((mat_price or 0.0) * waste_qty, 2),
                "is_whole_item": is_whole_item,
            }
        )
    result["materials"] = mat_detail

    skills = char_config.get("skills", {}) if char_config else {}
    market_data = char_config.get("market", {}).get(sell_hub.lower(), {}) if char_config else {}

    broker_rate = calc_broker_rate(skills, market_data)
    relist_discount = calc_relist_discount(skills)
    sales_tax_rate = calc_sales_tax_rate(skills)

    revenue = prod_price * recipe.prod_qty
    total_cost = total_mat_cost
    sci = _finite(prices.get_system_cost_index(system_id, "manufacturing", hub=sell_hub))

    # EIV 计算 & 安装费（加法结构）
    # 单一来源：全部材料都有 adjusted_price 才用官方 EIV，否则整项回退到市价 EIV。
    eiv_source = "market_fallback" if missing_adjusted else "adjusted"
    eiv = sum(qty * price for qty, price in (eiv_market_materials if missing_adjusted else eiv_materials))
    # structure_bonus: 传入的 0.0 表示 NPC 无加成 → 乘数 1.0
    # 传入的负值表示折扣（如 -0.1 → 乘数 0.9）
    sb_mult = 1.0 + structure_bonus
    alpha_tax = ALPHA_TAX if is_alpha else 0.0
    fee_detail = calc_job_cost_fees(
        eiv=eiv,
        sci=sci,
        structure_mult=sb_mult,
        facility_tax=facility_tax_pct / 100,
        alpha_tax=alpha_tax,
    )
    system_cost_fee = fee_detail["system_cost"]
    facility_tax_fee = fee_detail["facility_tax"]
    scc_fee = fee_detail["scc"]
    alpha_fee = fee_detail["alpha_tax"]
    installation_fee = fee_detail["total_fee"]
    total_cost += installation_fee

    broker_init = revenue * (broker_rate / 100)
    # 改单费（官方两段式，见 core.eve_formulas.calc_relist_fee）：
    #   ① 涨价差额 × 全额费率；② 新总价 × 费率 × (1 − 改单折扣)。
    # 无历史挂单价时用成本价近似 —— 假设已按成本挂单、改价到售价。
    unit_cost = total_cost / recipe.prod_qty if recipe.prod_qty > 0 else 0.0
    relist_delta = max(0.0, prod_price - unit_cost) * recipe.prod_qty
    broker_relist = calc_relist_fee(revenue, relist_delta, broker_rate, relist_discount) if include_relist else 0.0
    sales_tax = revenue * (sales_tax_rate / 100)
    total_cost += broker_init + broker_relist + sales_tax

    # 未取整原始值：供 calculate_personal_margin 复用，
    # 保证无库存时个人利润率与市场利润率在 2 位小数内严格相等
    result["revenue_per_run"] = revenue
    result["fees_per_run"] = installation_fee + broker_init + broker_relist + sales_tax

    # 研究成本（拷贝/发明）— T1 拷贝、T2/T3 发明，计入总成本
    total_cost += research_cost

    profit = revenue - total_cost

    # 时间计算（使用 calc_production_time）
    ind_lvl = skills.get(INDUSTRY, 0)
    adv_lvl = skills.get(ADVANCED_INDUSTRY, 0)
    actual_time = calc_production_time(
        base_time=recipe.base_time,
        industry_skill=ind_lvl,
        adv_industry_skill=adv_lvl,
        te_level=bp_te,
        structure_time_mod=structure_time_mod,
        required_skill_levels=[int(skills.get(n, 0) or 0) for n in bp_required_skills],
    )
    hours_per_run = actual_time / 3600
    # 未取整的秒级原始值：计划级聚合必须用它（hours_per_run 是 round 到 2 位的展示值，
    # 用它乘 runs 会把误差放大 —— 见 BL-014）。
    result["actual_time_seconds"] = actual_time
    margin_pct = profit / total_cost * 100 if total_cost > 0 else 0

    # 「自己造一件」的**个人口径**成本 = (材料 + 作业费 + 研究费) ÷ 单轮产出，
    # **剔除**卖出费用（经纪费 / 改单费 / 销售税）—— 那是「卖出去才产生的花费」，
    # 与「自己造一件要多少钱」无关。`cost_per_unit` 保持历史口径（含市场费用）不动。
    make_cost_per_unit = (
        round((total_mat_cost + installation_fee + research_cost) / recipe.prod_qty, 2) if recipe.prod_qty > 0 else 0.0
    )

    # 费用明细字典（与游戏安装费类目对齐）
    breakdown = {
        "bp_me": bp_me,
        "bp_te": bp_te,
        "isk_per_hour": 0.0,
        "revenue": round(revenue, 2),
        "material_cost": round(total_mat_cost, 2),
        "broker_init": round(broker_init, 2),
        "broker_relist": round(broker_relist, 2),
        "sales_tax": round(sales_tax, 2),
        # 安装费（Job Cost）— 与游戏内显示结构一致
        "eiv": round(eiv, 2),  # 预估物品价值
        "eiv_source": eiv_source,  # "adjusted"（官方）/ "market_fallback"（缺 adjusted_price 整项回退）
        "sci": round(sci, 4),  # 星系成本指数
        "system_cost": round(system_cost_fee, 2),  # 项目毛成本（星系成本指数 × EIV）
        "facility_tax": round(facility_tax_fee, 2),  # 设施税
        "scc_surcharge": round(scc_fee, 2),  # SCC 附加费
        "alpha_tax": round(alpha_fee, 2),  # Alpha 税
        "installation_fee": round(installation_fee, 2),  # 项目总费用
        "structure_bonus": round(structure_bonus, 4),
        "structure_time_mod": round(structure_time_mod, 4),
        "structure_mat_saving": round(structure_mat_saving, 4),
        "facility_tax_pct": round(facility_tax_pct, 2),
        "broker_rate": round(broker_rate, 3),
        "sales_tax_rate": round(sales_tax_rate, 3),
        "relist_discount": round(relist_discount, 1),
        "research_cost": round(research_cost, 2),  # 拷贝/发明研究成本
    }

    cost_per_unit = round(total_cost / recipe.prod_qty, 2) if recipe.prod_qty > 0 and math.isfinite(total_cost) else 0.0

    if profit <= 0:
        result.update(
            {
                "margin_pct": round(_finite(margin_pct), 2),
                "profit_per_run": round(_finite(profit), 2),
                "cost_per_unit": cost_per_unit,
                # 负利润分支同样给「自己造一件」的个人口径成本（料钱 + 作业费 + 研究费，
                # 不含经纪费/改单费/销售税）—— 拆解母项常常是负市场利润，这里漏了就没数
                "make_cost_per_unit": make_cost_per_unit,
                "hours_per_run": round(_finite(hours_per_run), 2),
                "revenue_per_unit": round(prod_price, 2),
                "breakdown": breakdown,
            }
        )
        return result

    isk_per_hour = _finite(profit / hours_per_run if hours_per_run > 0 else 0)
    volume = prices.get_volume(recipe.product_type_id, "total", sell_hub)
    if volume == 0:
        breakdown.update({"isk_per_hour": round(isk_per_hour, 2)})
        result.update(
            {
                "score": 0.0,
                "profit_per_run": round(_finite(profit), 2),
                "margin_pct": round(_finite(margin_pct), 2),
                "isk_per_hour": round(isk_per_hour, 2),
                "cost_per_unit": cost_per_unit,
                "make_cost_per_unit": make_cost_per_unit,
                "revenue_per_unit": round(prod_price, 2),
                "hours_per_run": round(_finite(hours_per_run), 2),
                "status": "",
                "breakdown": breakdown,
            }
        )
        return result

    profit_score = min(margin_pct * 4, 40)
    volume_factor = min(volume / 5_000_000, 1.0)
    volume_score = volume_factor * 30
    efficiency_score = min(isk_per_hour / 50_000_000 * 30, 30)
    total_score = _finite(profit_score + volume_score + efficiency_score)

    breakdown.update(
        {
            "profit_score": round(profit_score, 1),
            "volume_score": round(volume_score, 1),
            "efficiency_score": round(efficiency_score, 1),
            "isk_per_hour": round(isk_per_hour, 2),
        }
    )

    result.update(
        {
            "score": round(total_score, 1),
            "profit_per_run": round(_finite(profit), 2),
            "margin_pct": round(_finite(margin_pct), 2),
            "isk_per_hour": round(isk_per_hour, 2),
            "cost_per_unit": cost_per_unit,
            "make_cost_per_unit": make_cost_per_unit,
            "revenue_per_unit": round(prod_price, 2),
            "hours_per_run": round(_finite(hours_per_run), 2),
            "status": "",
            "breakdown": breakdown,
        }
    )

    return result


# ════════════════════════════════════════════════════════════════
#  贸易评分纯函数
# ════════════════════════════════════════════════════════════════


def calc_trade_score(
    *,
    type_id: int,
    buy_price: float,
    sell_price: float,
    volume_m3: float,
    prices: PriceProvider,
    char_config: dict | None,
    buy_hub: str,
    sell_hub: str,
    quantity: int,
) -> dict:
    """纯函数：给定买卖价/体积/成交量，计算贸易评分结果 dict。

    输出与重构前 ScoringService.calc_trade_score 完全一致。
    """
    result = {
        "score": 0.0,
        "buy_cost": 0.0,
        "sell_revenue": 0.0,
        "gross_profit": 0.0,
        "margin_pct": 0.0,
        "profit_per_m3": 0.0,
        "status": "",
    }
    if not (math.isfinite(buy_price) and math.isfinite(sell_price) and math.isfinite(volume_m3)) or quantity <= 0:
        return result

    skills = char_config.get("skills", {}) if char_config else {}
    market_data_buy = char_config.get("market", {}).get(buy_hub.lower(), {}) if char_config else {}
    market_data_sell = char_config.get("market", {}).get(sell_hub.lower(), {}) if char_config else {}

    broker_rate = calc_broker_rate(skills, market_data_buy)
    relist_discount = calc_relist_discount(skills)
    sales_tax_rate = calc_sales_tax_rate(skills)
    sell_rate = calc_broker_rate(skills, market_data_sell)

    buy_total = buy_price * quantity
    buy_broker_init = buy_total * (broker_rate / 100)
    buy_broker_relist = calc_relist_fee(buy_total, 0.0, broker_rate, relist_discount)
    buy_cost = buy_total + buy_broker_init + buy_broker_relist

    sell_total = max(0.0, sell_price * quantity)
    sell_broker_init = sell_total * (sell_rate / 100)
    sell_relist_delta = max(0.0, sell_price - buy_price) * quantity if sell_price > 0 else 0.0
    sell_broker_relist = calc_relist_fee(sell_total, sell_relist_delta, sell_rate, relist_discount)
    sell_sales_tax = sell_total * (sales_tax_rate / 100)
    sell_revenue = sell_total - sell_broker_init - sell_broker_relist - sell_sales_tax

    gross_profit = sell_revenue - buy_cost
    margin_pct = gross_profit / buy_cost * 100 if buy_cost > 0 else 0
    total_vol = volume_m3 * max(1, quantity)
    profit_per_m3 = gross_profit / total_vol if total_vol > 0 else gross_profit

    if gross_profit <= 0:
        result["margin_pct"] = round(margin_pct, 2)
        result["buy_cost"] = round(buy_cost, 2)
        result["sell_revenue"] = round(sell_revenue, 2)
        result["gross_profit"] = round(gross_profit, 2)
        return result

    volume = prices.get_volume(type_id, "total", sell_hub)
    if volume == 0:
        result.update(
            {
                "score": 0.0,
                "buy_cost": round(buy_cost, 2),
                "sell_revenue": round(sell_revenue, 2),
                "gross_profit": round(gross_profit, 2),
                "margin_pct": round(margin_pct, 2),
                "profit_per_m3": round(profit_per_m3, 2),
            }
        )
        return result

    margin_score = min(margin_pct * 5, 50)
    volume_factor = min(volume / 5_000_000, 1.0)
    vol_score = volume_factor * 50
    total_score = margin_score + vol_score

    result.update(
        {
            "score": round(total_score, 1),
            "buy_cost": round(buy_cost, 2),
            "sell_revenue": round(sell_revenue, 2),
            "gross_profit": round(gross_profit, 2),
            "margin_pct": round(margin_pct, 2),
            "profit_per_m3": round(profit_per_m3, 2),
        }
    )

    return result


# ════════════════════════════════════════════════════════════════
#  反应评分纯函数
# ════════════════════════════════════════════════════════════════

REACTION_INSTALL_FEE_RATE = 0.05


def calc_reaction_score(
    *,
    product_type_id: int,
    prod_qty: int,
    base_time: int,
    prod_price: float,
    materials: tuple[tuple[int, str, int], ...],
    prices: PriceProvider,
    char_config: dict | None,
    mat_source_hub: str,
    sell_hub: str,
    price_type_mat: str,
    system_id: int | None,
    structure_cost_mult: float = 1.0,
    structure_mat_saving: float = 1.0,
    structure_time_mod: float = 1.0,
    facility_tax_pct: float = 0.0,
    mat_price_mult: float = 1.0,
    system_security: float | None = None,
) -> dict:
    """纯函数：给定反应蓝图/材料/价格，计算反应评分结果 dict。

    ``structure_cost_mult`` 为正值结构成本倍率（1.0 为无加成，0.95 为 -5%）；
    ``mat_price_mult`` 仅作用于材料买入价；安装费走 ``calc_job_cost_fees``。
    """
    result = {
        "score": 0.0,
        "profit_per_run": 0.0,
        "margin_pct": 0.0,
        "isk_per_hour": 0.0,
        "cost_per_unit": 0.0,
        # 个人口径单件自制成本（材料 + 作业费 ÷ 单轮产出，**不含**卖出费用）+ 单轮产出
        "make_cost_per_unit": 0.0,
        "output_qty": int(prod_qty),
        "revenue_per_unit": 0.0,
        "hours_per_run": 0.0,
        "status": "",
        "breakdown": {},
    }
    if prod_qty <= 0 or not math.isfinite(prod_price):
        return result
    mat_price_mult = _finite(mat_price_mult, 1.0)
    facility_tax_pct = _finite(facility_tax_pct)
    structure_cost_mult = _finite(structure_cost_mult, 1.0)

    structure_mat_saving = max(0.0, _finite(structure_mat_saving, 1.0))
    structure_time_mod = max(0.0, _finite(structure_time_mod, 1.0))
    if system_security is not None and float(system_security) >= 0.45:
        result["status"] = "高安禁止反应"

    total_mat_cost = 0.0
    eiv_items: list[tuple[int, float]] = []
    mat_detail = []
    for mat_id, mat_name, mat_qty in materials:
        eff_qty = max(1, math.ceil(mat_qty * structure_mat_saving - 1e-10)) if mat_qty > 0 else 0
        raw_mkt_price = _finite(prices.get_price(mat_id, price_type_mat, mat_source_hub) or 0.0)
        mat_price = raw_mkt_price * mat_price_mult
        if mat_price:
            total_mat_cost += eff_qty * mat_price
        adj_price = _finite(prices.get_adjusted_price(mat_id) or 0.0)
        eiv_unit = adj_price if adj_price > 0 else raw_mkt_price
        eiv_items.append((mat_qty, eiv_unit))
        mat_detail.append(
            {
                "name": mat_name,
                "type_id": mat_id,
                "base_qty": mat_qty,
                "qty": eff_qty,
                "unit_price": mat_price,
                "subtotal": round(mat_price * eff_qty, 2),
            }
        )
    result["materials"] = mat_detail

    # 从人物配置读取费率
    skills = char_config.get("skills", {}) if char_config else {}
    market_data = char_config.get("market", {}).get(sell_hub.lower(), {}) if char_config else {}

    broker_rate = calc_broker_rate(skills, market_data)
    relist_discount = calc_relist_discount(skills)
    sales_tax_rate_val = calc_sales_tax_rate(skills)

    revenue = prod_price * prod_qty
    total_cost = total_mat_cost
    sci = _finite(prices.get_system_cost_index(system_id, "reaction", hub=mat_source_hub))
    # F2: 反应安装费基数 = 投入品基础 EIV（Σ base_qty × adjusted_price），非产出 5%
    install_base = calc_eiv(eiv_items)
    structure_mult = max(0.0, float(structure_cost_mult))
    fee_detail = calc_job_cost_fees(
        eiv=install_base,
        sci=sci,
        structure_mult=structure_mult,
        facility_tax=facility_tax_pct / 100,
    )
    reaction_install_fee = fee_detail["total_fee"]
    total_cost += reaction_install_fee
    broker_init = revenue * (broker_rate / 100)
    # 反应无「改价前挂单价」可依据，按同价改单建模（差额段 0）：只收新总价的折扣段，
    # 与制造/贸易共用同一份官方两段式实现。
    broker_relist = calc_relist_fee(revenue, 0.0, broker_rate, relist_discount)
    sales_tax = revenue * (sales_tax_rate_val / 100)
    total_cost += broker_init + broker_relist + sales_tax

    profit = revenue - total_cost
    margin_pct = profit / total_cost * 100 if total_cost > 0 else 0

    # 反应时间：客户端技能文案「45746 反应理论：每升一级，反应时间减少 4%」
    # （高级工业理论的文案只管「制造和研究时间」，不含反应）
    reactions_lvl = min(5, max(0, int(skills.get(REACTIONS, 0) or 0)))
    skill_mod = 1 - REACTIONS_SKILL_MULT * reactions_lvl
    actual_time = base_time * skill_mod * structure_time_mod
    hours_per_run = actual_time / 3600

    # 「自己造一件」的**个人口径**成本 = (材料 + 反应作业费) ÷ 单轮产出，
    # **剔除**卖出费用（经纪费 / 改单费 / 销售税）；`cost_per_unit` 保持历史口径不动。
    make_cost_per_unit = round((total_mat_cost + reaction_install_fee) / prod_qty, 2) if prod_qty > 0 else 0.0
    isk_per_hour = profit / hours_per_run if hours_per_run > 0 else 0

    breakdown = {
        "isk_per_hour": round(isk_per_hour, 2),
        "revenue": round(revenue, 2),
        "material_cost": round(total_mat_cost, 2),
        "broker_init": round(broker_init, 2),
        "broker_relist": round(broker_relist, 2),
        "sales_tax": round(sales_tax, 2),
        "system_cost": fee_detail["system_cost"],
        "facility_tax": fee_detail["facility_tax"],
        "scc_surcharge": fee_detail["scc"],
        "reaction_install_fee": round(reaction_install_fee, 2),
        "install_base": round(install_base, 2),
        "sci": round(sci, 4),
        "structure_cost_mult": round(structure_mult, 4),
        "structure_bonus": round(structure_mult - 1.0, 4),
        "structure_mat_saving": round(structure_mat_saving, 4),
        "structure_time_mod": round(structure_time_mod, 4),
        "facility_tax_pct": round(facility_tax_pct, 2),
        "broker_rate": round(broker_rate, 3),
        "sales_tax_rate": round(sales_tax_rate_val, 3),
        "relist_discount": round(relist_discount, 1),
    }

    cost_per_unit = round(total_cost / prod_qty, 2) if prod_qty > 0 and math.isfinite(total_cost) else 0.0

    if profit <= 0:
        result.update(
            {
                "margin_pct": round(_finite(margin_pct), 2),
                "profit_per_run": round(_finite(profit), 2),
                "cost_per_unit": cost_per_unit,
                "make_cost_per_unit": make_cost_per_unit,
                "hours_per_run": round(_finite(hours_per_run), 2),
                "revenue_per_unit": round(prod_price, 2),
                "breakdown": breakdown,
            }
        )
        return result

    volume = prices.get_volume(product_type_id, "total", sell_hub)
    if volume == 0:
        result.update(
            {
                "score": 0.0,
                "profit_per_run": round(_finite(profit), 2),
                "margin_pct": round(_finite(margin_pct), 2),
                "isk_per_hour": round(_finite(isk_per_hour), 2),
                "cost_per_unit": cost_per_unit,
                "make_cost_per_unit": make_cost_per_unit,
                "revenue_per_unit": round(prod_price, 2),
                "hours_per_run": round(_finite(hours_per_run), 2),
                "status": result["status"],
                "breakdown": breakdown,
            }
        )
        return result

    profit_score = min(margin_pct * 4, 40)  # 10% = 40分
    volume_factor = min(volume / 5_000_000, 1.0)
    volume_score = volume_factor * 30  # 500万 = 30分
    efficiency_score = min(isk_per_hour / 50_000_000 * 30, 30)  # 5000万/h = 30分

    total_score = _finite(profit_score + volume_score + efficiency_score)
    breakdown.update(
        {
            "profit_score": round(profit_score, 1),
            "volume_score": round(volume_score, 1),
            "efficiency_score": round(efficiency_score, 1),
        }
    )

    result.update(
        {
            "score": round(total_score, 1),
            "profit_per_run": round(_finite(profit), 2),
            "margin_pct": round(_finite(margin_pct), 2),
            "isk_per_hour": round(_finite(isk_per_hour), 2),
            "cost_per_unit": cost_per_unit,
            "make_cost_per_unit": make_cost_per_unit,
            "revenue_per_unit": round(prod_price, 2),
            "hours_per_run": round(_finite(hours_per_run), 2),
            "status": result["status"],
            "breakdown": breakdown,
        }
    )

    return result
