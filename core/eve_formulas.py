"""
EVE Online 游戏公式常量。

来源:
- 制造: https://wiki.eveuniversity.org/Manufacturing
- 贸易: https://wiki.eveuniversity.org/Trade
"""

import math

from core.constants import (
    HUB_NAMES,  # noqa: F401 — re-export
    TRADE_HUB_IDS,
)
from core.skill_keys import (
    ACCOUNTING,
    ADVANCED_BROKER_RELATIONS,
    BROKER_RELATIONS,
    REPROCESSING,
    REPROCESSING_EFFICIENCY,
)

# ════════════════════════════════════════════════════
#  经纪人费（NPC 空间站）— Broker Fee = 3% − 0.3%×BrokerRelations
#                                       − 0.03%×faction − 0.02%×corp，下限 1%
#  来源: https://wiki.eveuniversity.org/Tax（2026-05-23 修订）+
#        https://wiki.eveuniversity.org/Skills:Trade
#  注意: 玩家 Upwell 结构市场的经纪人费由结构主设定，技能无效（wiki 明示），
#        本公式只适用 NPC 空间站。
# ════════════════════════════════════════════════════
BROKER_FEE_BASE = 3.0
BROKER_RELATION_MULT = 0.3  # 经纪人关系学每级 -0.3 个百分点
STANDING_FACTION_WEIGHT = 0.03  # 势力声望每点 -0.03 个百分点
STANDING_CORP_WEIGHT = 0.02  # 军团声望每点 -0.02 个百分点
BROKER_FEE_MIN = 1.0  # NPC 空间站下限 1%
BROKER_FEE_MIN_ISK = 100.0  # EVE 市场单笔挂单最低经纪人费 100 ISK

# ════════════════════════════════════════════════════
#  制造 — 来源: https://wiki.eveuniversity.org/Manufacturing
# ════════════════════════════════════════════════════
INDUSTRY_SKILL_MULT = 0.04  # 工业理论 (3380) 每级 -4% 时间
ADV_INDUSTRY_SKILL_MULT = 0.03  # 高级工业理论 (3388) 每级 -3% 时间
TE_MULT_PER_LEVEL = 0.01  # TE 每级 -1% 时间

# ════════════════════════════════════════════════════
#  贸易 — 来源: https://wiki.eveuniversity.org/Tax +
#        https://wiki.eveuniversity.org/Skills:Trade
#  2019-07 改版后会计学 -11%/级；2025-03-12.1 销售税 4% → 7.5%；
#  高级经纪人关系学 +6 个百分点/级（V 级 = 80% 折扣）。
# ════════════════════════════════════════════════════
ACCOUNTING_MULT = 0.11  # 会计学每级 -11% 销售税
SALES_TAX_BASE = 7.5  # 基础销售税率（2025-03-12.1 起）
ADV_BROKER_DISCOUNT = 6  # 高级经纪人关系学每级 +6 个百分点改单折扣
RELIST_BASE_DISCOUNT = 50  # 0 级时改单折扣 50%

# ════════════════════════════════════════════════════
#  精炼 — 来源: https://wiki.eveuniversity.org/Reprocessing
# ════════════════════════════════════════════════════
REPROCESSING_STATION_BASE = 0.50  # NPC 空间站基础精炼率
REPROCESSING_FACILITY_BONUS = 0.52  # 玩家设施基础精炼率（Tatara；Citadel/工程复合体 0.50、Athanor 0.51）
REPROCESSING_IMPLANT_MULT = 0.02  # 精炼植入体插件每级加成
# 技能系数取自**客户端 SDE 的技能描述**（第一方文案，比 wiki 硬）：
#   3385 提炼学概论「每升一级，矿石和冰矿提炼产出提高 3%」
#   3389 提炼效率理论「每升一级…提高 2%」
SKILL_REPROCESSING = 0.03
SKILL_REPROCESSING_EFFICIENCY = 0.02
SKILL_SPECIALIZATION = 0.02  # 矿石专精（如凡晶石处理技术）每级 +2%
# 上限：NPC 站满技能 = 50% × 1.15 × 1.10 × 1.10 = 69.58%（EVEWiki「NPC 站满技能 70%」；
# 旧值 0.575 是误把 wiki 产率表里「概论V、效率理论0」那一格当成了封顶值）
# NPC 空间站满技能 + 4% 脑插理论上限 = 0.50 * 1.15 * 1.10 * 1.10 * 1.04 = 0.72358
REPROCESSING_MAX_YIELD_NPC = 0.75
# 玩家结构「完美精炼」上限 90.6%（Tatara + 满技能 + T2 rig + 零安 + 4% 植入体 = 90.63%）
REPROCESSING_MAX_YIELD_FACILITY = 0.9063
# 非矿废料提炼（Scrapmetal Processing）：50% × (1 + 2% × 等级)，上限 55%，不受建筑/改件/安等/脑插影响
REPROCESSING_SCRAP_BASE = 0.50
REPROCESSING_SCRAP_SKILL_MULT = 0.02
REPROCESSING_MAX_YIELD_SCRAP = 0.55
# Upwell 结构角色加成倍率（EVE Reprocessing 公式：基础 50% + 改件(1%/3%) × 安等 × 结构角色加成）
REPROCESSING_STRUCTURE_ROLE_BONUS: dict[str, float] = {
    "citadel": 1.00,
    "engineering_complex": 1.00,
    "athanor": 1.02,
    "tatara": 1.055,
}
# 兼容旧引用：保留 REPROCESSING_STRUCTURE_BASE 映射
REPROCESSING_STRUCTURE_BASE: dict[str, float] = {
    "citadel": 0.50,
    "engineering_complex": 0.50,
    "athanor": 0.51,
    "tatara": 0.5275,
}

# ════════════════════════════════════════════════════
#  辅助函数
# ════════════════════════════════════════════════════


def _hub_region_id(hub: str | None) -> int:
    """hub 名称 → region_id，None 或未知时默认 Jita"""
    if hub is None:
        return TRADE_HUB_IDS["Jita"]
    return TRADE_HUB_IDS.get(hub, TRADE_HUB_IDS["Jita"])


# ════════════════════════════════════════════════════
#  精炼产出率计算
# ════════════════════════════════════════════════════


def _finite_float(value: object, default: float = 0.0) -> float:
    """安全转为有限浮点数；bool / NaN / Inf / 非法类型回退 default。"""
    if isinstance(value, bool) or value is None:
        return default
    try:
        v = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def _clamp_skill(value: object, max_level: int = 5) -> int:
    """将技能等级钳制到 [0, max_level]，防止异常输入算出负税率或超额加成。"""
    if isinstance(value, bool):
        return 0
    try:
        lvl = int(value or 0)  # type: ignore[call-overload]
    except (TypeError, ValueError, OverflowError):
        return 0
    return int(min(max(0, lvl), max_level))


def calc_refining_yield(
    skills: dict | None = None,
    *,
    is_player_facility: bool = False,
    station_base: float | None = None,
    structure_type: str | None = None,
    security_mult: float = 0.0,
    rig_mult: float = 0.0,
    implant_bonus: float = 0.0,
    ore_skill_level: int = 0,
    is_scrap: bool = False,
    scrapmetal_skill: int = 0,
) -> float:
    """计算精炼产出率 (0.0~1.0)。

    - 非矿废料（``is_scrap=True``）：``0.50 × (1 + 0.02 × ScrapmetalProcessing)``，上限 55%，
      不受建筑、改件、安等或脑插影响。
    - 矿石/冰矿：
      - 玩家结构：``(0.50 + rig_add) × (1 + sec_bonus if rig_add > 0 else 1) × role_bonus × 技能 × 脑插``
      - NPC 空间站：``station_base × 技能 × 脑插``（不再错误截断在 70%）
    """
    skills = skills or {}
    if is_scrap:
        lvl = _clamp_skill(scrapmetal_skill or skills.get("scrapmetal_processing", 0) or skills.get("12196", 0))
        return min(REPROCESSING_SCRAP_BASE * (1.0 + REPROCESSING_SCRAP_SKILL_MULT * lvl), REPROCESSING_MAX_YIELD_SCRAP)

    skill_mult = (
        (1.0 + SKILL_REPROCESSING * _clamp_skill(skills.get(REPROCESSING, 0)))
        * (1.0 + SKILL_REPROCESSING_EFFICIENCY * _clamp_skill(skills.get(REPROCESSING_EFFICIENCY, 0)))
        * (1.0 + SKILL_SPECIALIZATION * _clamp_skill(ore_skill_level))
        * (1.0 + max(0.0, _finite_float(implant_bonus, 0.0)))
    )
    if station_base is not None:
        base = max(0.0, _finite_float(station_base, REPROCESSING_STATION_BASE))
        max_yield = REPROCESSING_MAX_YIELD_FACILITY if is_player_facility else REPROCESSING_MAX_YIELD_NPC
        return min(base * skill_mult, max_yield)
    if is_player_facility:
        rig_add = max(0.0, _finite_float(rig_mult, 0.0))
        # EVE 规则：只有安装了精炼改件（T1 +1% / T2 +3%）才会触发星系安等加成
        sec_factor = (1.0 + max(0.0, _finite_float(security_mult, 0.0))) if rig_add > 0.0 else 1.0
        role_bonus = REPROCESSING_STRUCTURE_ROLE_BONUS.get(structure_type or "tatara", 1.055)
        facility_base = (REPROCESSING_STATION_BASE + rig_add) * sec_factor * role_bonus
        return min(facility_base * skill_mult, REPROCESSING_MAX_YIELD_FACILITY)
    return min(REPROCESSING_STATION_BASE * skill_mult, REPROCESSING_MAX_YIELD_NPC)


# ════════════════════════════════════════════════════
#  共享费率计算 — 制造/贸易评分共用
# ════════════════════════════════════════════════════


def calc_broker_rate(
    skills: dict,
    market_data: dict,
    *,
    base_rate: float = BROKER_FEE_BASE,
    structure_broker_fee_pct: float | None = None,
) -> float:
    """计算 NPC 空间站经纪人费率 (%)。

    公式（EVE Uni `Tax`，2026-05）：``3% − 0.3%×BR − 0.03%×F − 0.02%×C``，下限 1%。
    声望缺失按 0 处理（= 无声望加成，最差档）；负声望会抬高费率，与游戏一致。
    玩家 Upwell 结构市场由结构主定价、技能无效，本函数不适用。
    """
    custom_fee = structure_broker_fee_pct
    if custom_fee is None and isinstance(market_data, dict):
        custom_fee = market_data.get("custom_broker_fee_pct")
    if custom_fee is not None and not isinstance(custom_fee, bool):
        try:
            cf = float(custom_fee)
        except (TypeError, ValueError):
            cf = math.nan
        if math.isfinite(cf):
            return max(0.0, cf)
    broker_rel = _clamp_skill(skills.get(BROKER_RELATIONS, 0))
    faction_standing = _finite_float(market_data.get("faction_standing", 0.0), 0.0)
    corp_standing = _finite_float(market_data.get("corp_standing", 0.0), 0.0)
    rate = (
        _finite_float(base_rate, BROKER_FEE_BASE)
        - BROKER_RELATION_MULT * broker_rel
        - STANDING_FACTION_WEIGHT * faction_standing
        - STANDING_CORP_WEIGHT * corp_standing
    )
    return max(BROKER_FEE_MIN, rate)


def calc_relist_discount(skills: dict) -> float:
    """计算改单折扣 (%)。基础 50%，高级经纪人关系学每级 +6 个百分点（V 级 = 80%）。"""
    adv_rel = _clamp_skill(skills.get(ADVANCED_BROKER_RELATIONS, 0))
    return min(RELIST_BASE_DISCOUNT + adv_rel * ADV_BROKER_DISCOUNT, 100)


def calc_sales_tax_rate(skills: dict) -> float:
    """计算销售税率 (%)。基础 7.5%，会计学每级 -11%（V 级 = 3.375%）。"""
    accounting = _clamp_skill(skills.get(ACCOUNTING, 0))
    return max(0.0, SALES_TAX_BASE * (1 - ACCOUNTING_MULT * accounting))


def calc_relist_fee(
    new_total: float,
    price_increase: float,
    broker_rate_pct: float,
    relist_discount_pct: float,
) -> float:
    """改单费（ISK）—— 官方两段式（EVE Uni `Skills:Trade`「Advanced Broker Relations」）：

    1. 涨价差额按**全额**经纪人费率计：``max(0, 涨价差额) × rate``（降价时该段为 0）；
    2. 新总价按**折扣后**费率计：``新总价 × rate × (1 − 改单折扣)``。

    两段相加即本次改单的经纪人费用（初始挂单费另计、不退）。
    """
    rate = max(0.0, _finite_float(broker_rate_pct, 0.0)) / 100.0
    delta = max(0.0, _finite_float(price_increase, 0.0))
    discount = min(max(0.0, _finite_float(relist_discount_pct, 0.0)), 100.0) / 100.0
    return delta * rate + max(0.0, _finite_float(new_total, 0.0)) * rate * (1.0 - discount)
