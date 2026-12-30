"""市场经济晴雨表纯内存重算子模块：基于已缓存序列重算训练画像、SP 成本表与分位指标。"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from services.infra.name_resolver import pick_item_name

_ACCELERATOR_SPECS: tuple[tuple[tuple[str, ...], int, float], ...] = (
    (("天才", "genius"), 12, 24.0),
    (("大师", "master-at-arms", "master at arms"), 10, 24.0),
    (("专精", "specialist"), 10, 48.0),
    (("专家", "expert"), 8, 48.0),
    (("高级", "advanced"), 8, 24.0),
    (("强效", "potent"), 6, 24.0),
    (("延长", "extended"), 6, 48.0),
    (("标准", "standard"), 4, 24.0),
    (("基础", "basic"), 4, 24.0),
    (("原型", "prototype"), 2, 24.0),
)


def _estimate_accelerator_specs(name: str) -> tuple[int, float] | None:
    """估算脑部加速器的 `(属性加成, 基础持续小时)`；非加速器返回 None。"""
    s = str(name or "").strip()
    if not s:
        return None
    s_low = s.lower()
    for markers, bonus, hours in _ACCELERATOR_SPECS:
        if any((m in s) or (m in s_low) for m in markers):
            return (bonus, hours)
    if "脑部加速器" in s or "cerebral accelerator" in s_low:
        return (4, 24.0)
    return None


def recompute_economic_barometer_in_memory(
    base: dict[str, Any],
    *,
    days: int | None = None,
    remap_mode: str = "optimal",
    implant_bonus: int = 5,
    biology_level: int = 5,
    sp_tier: str = "50m_80m",
    sales_tax_pct: float | None = None,
    broker_fee_pct: float = 0.0,
    trade_mode: str = "sell_order",
    monthly_plex: float = 500.0,
) -> dict[str, Any] | None:
    """纯内存重算经济晴雨表画像（零 SQLite 查询，<1ms）。

    若 `base` 缺少缓存原始序列或请求天数超过已缓存窗口，返回 None 由调用方回退查库。
    """
    from services.infra.ui_text import text as t

    if not isinstance(base, dict) or not base:
        return None
    raw_series = base.get("_raw_series")
    if not isinstance(raw_series, dict):
        return None
    max_days = int(raw_series.get("max_days") or base.get("days") or 365)
    target_days = int(days or base.get("days") or max_days)
    if target_days > max_days:
        return None

    from core.eve_formulas import SALES_TAX_BASE

    tax_pct = float(SALES_TAX_BASE) if sales_tax_pct is None else max(0.0, float(sales_tax_pct))
    broker_pct = max(0.0, float(broker_fee_pct))
    tax_rate = tax_pct / 100.0
    broker_rate = broker_pct / 100.0
    mode_key = "dual_order" if str(trade_mode or "").strip().lower() == "dual_order" else "sell_order"
    m_plex = max(50.0, min(1000.0, float(monthly_plex)))
    from services.market.market_chain_core.constants import HUB_REGION_NAMES

    rid_b = int(base.get("region_id") or 10000002)
    hub_zh, hub_en = HUB_REGION_NAMES.get(rid_b, (f"区域 {rid_b}", f"Region {rid_b}"))
    mode_zh = "挂买收抽+挂卖出浆" if mode_key == "dual_order" else "吃卖买抽+挂卖出浆"
    mode_en = "bid extractor + ask injector" if mode_key == "dual_order" else "take extractor + ask injector"
    price_basis_text = t(
        f"现价优先 {hub_zh} 实时盘口卖价（无盘口回退历史均价）· {mode_zh}（销售税 {tax_pct:.2f}% / 中介费 {broker_pct:.2f}%）· 基准 {int(m_plex)} PLEX/月",
        f"Spot prefers {hub_en} live sell quote (fallback history avg) · {mode_en} (tax {tax_pct:.2f}% / broker {broker_pct:.2f}%) · {int(m_plex)} PLEX/mo",
    )

    remap_raw = str(remap_mode or "").strip().lower()
    remap_key = "balanced" if remap_raw in ("balanced", "unremapped") else "optimal"
    prim, sec = (20, 20) if remap_key == "balanced" else (27, 21)
    imp = max(0, min(5, int(implant_bonus)))
    bio = max(0, min(5, int(biology_level)))
    tier_key = str(sp_tier or "50m_80m").strip().lower()
    tier_key = {
        "lt5m": "under_5m",
        "lt_5m": "under_5m",
        "5to50m": "5m_50m",
        "5_50m": "5m_50m",
        "50to80m": "50m_80m",
        "50_80m": "50m_80m",
        "gt80m": "over_80m",
        "gt_80m": "over_80m",
    }.get(tier_key, tier_key)
    if tier_key not in ("under_5m", "5m_50m", "50m_80m", "over_80m"):
        tier_key = "50m_80m"

    sp_per_hour = 60.0 * ((prim + imp) + 0.5 * (sec + imp))
    monthly_sp = int(round(sp_per_hour * 24.0 * 30.0))
    monthly_extractions = round(monthly_sp / 500_000.0, 2)
    training_profile: dict[str, Any] = {
        "remap_mode": remap_key,
        "implant_bonus": imp,
        "biology_level": bio,
        "sp_tier": tier_key,
        "sp_per_hour": round(sp_per_hour, 1),
        "monthly_sp": monthly_sp,
        "monthly_extractions": monthly_extractions,
        "monthly_plex": m_plex,
    }

    plex_p = base.get("plex_price")
    ext_p = base.get("extractor_price")
    inj_p = base.get("injector_price")
    small_inj_p = base.get("small_injector_price")

    brain_profit: float | None = None
    brain_margin: float | None = None
    if ext_p is not None and inj_p is not None and float(ext_p) > 0:
        buy_cost = float(ext_p) * (1.0 + broker_rate) if mode_key == "dual_order" else float(ext_p)
        sell_net = float(inj_p) * (1.0 - tax_rate - broker_rate)
        brain_profit = round(sell_net - buy_cost, 2)
        brain_margin = round(brain_profit / buy_cost * 100.0, 2) if buy_cost > 0 else None

    omega_monthly_isk = round(m_plex * float(plex_p), 2) if plex_p is not None else None
    single_slot_monthly_gross = round(monthly_extractions * brain_profit, 2) if brain_profit is not None else None
    breakeven_plex_isk = round(single_slot_monthly_gross / m_plex, 2) if single_slot_monthly_gross is not None else None
    breakeven_plex_500 = round(single_slot_monthly_gross / 500.0, 2) if single_slot_monthly_gross is not None else None
    skill_farm_monthly_net = (
        round(single_slot_monthly_gross - omega_monthly_isk, 2)
        if (single_slot_monthly_gross is not None and omega_monthly_isk is not None)
        else None
    )

    def _sp_row(
        method: str,
        sp_gain: int | None,
        unit_price: float | None,
        note: str = "",
        *,
        is_user_tier: bool = False,
        time_1m_sp: str = "—",
    ) -> dict[str, Any]:
        isk_per_100k: float | None = None
        cost_1m_sp: float | None = None
        if unit_price is not None and unit_price > 0 and sp_gain is not None and sp_gain > 0:
            isk_per_100k = round(unit_price / (sp_gain / 100_000.0), 2)
            cost_1m_sp = round(unit_price * (1_000_000.0 / sp_gain), 2)
        return {
            "method": method,
            "sp_gain": sp_gain,
            "unit_price": round(unit_price, 2) if unit_price is not None else None,
            "isk_per_100k_sp": isk_per_100k,
            "cost_1m_sp": cost_1m_sp,
            "time_1m_sp": time_1m_sp,
            "note": note,
            "is_user_tier": is_user_tier,
            "recommended": False,
        }

    remap_label = (
        t("优化洗点 27/21", "Optimized remap 27/21")
        if remap_key == "optimal"
        else t("均衡属性 20/20", "Balanced attributes 20/20")
    )
    omega_time_1m = t(
        f"约 {1_000_000.0 / sp_per_hour / 24.0:.1f} 天",
        f"About {1_000_000.0 / sp_per_hour / 24.0:.1f} days",
    )
    omega_row = _sp_row(
        t(
            f"{int(m_plex)} PLEX 月卡自然训练（+{imp}脑插 · {remap_label}）",
            f"{int(m_plex)} PLEX monthly natural training (+{imp} implant · {remap_label})",
        ),
        monthly_sp,
        omega_monthly_isk,
        t(
            f"约 {monthly_extractions:.2f} 管/月 · {sp_per_hour:.0f} SP/h",
            f"About {monthly_extractions:.2f} extractors/month · {sp_per_hour:.0f} SP/h",
        ),
        is_user_tier=True,
        time_1m_sp=omega_time_1m,
    )
    sp_cost_table: list[dict[str, Any]] = [
        omega_row,
        _sp_row(
            t("大型技能注入器（50万SP 档，<500万SP）", "Large Skill Injector (500k SP tier, <5M SP)"),
            500_000,
            inj_p,
            t("新号无衰减", "No decay on new characters"),
            is_user_tier=(tier_key == "under_5m"),
            time_1m_sp=t("瞬间完成", "Instant"),
        ),
        _sp_row(
            t("大型技能注入器（40万SP 档，500万~5000万SP）", "Large Skill Injector (400k SP tier, 5M–50M SP)"),
            400_000,
            inj_p,
            t("常规主力号", "Regular main character"),
            is_user_tier=(tier_key == "5m_50m"),
            time_1m_sp=t("瞬间完成", "Instant"),
        ),
        _sp_row(
            t("大型技能注入器（30万SP 档，5000万~8000万SP）", "Large Skill Injector (300k SP tier, 50M–80M SP)"),
            300_000,
            inj_p,
            t("进阶老号", "Advanced older character"),
            is_user_tier=(tier_key == "50m_80m"),
            time_1m_sp=t("瞬间完成", "Instant"),
        ),
        _sp_row(
            t("大型技能注入器（15万SP 档，>8000万SP）", "Large Skill Injector (150k SP tier, >80M SP)"),
            150_000,
            inj_p,
            t("老号重衰减", "Heavy decay on old characters"),
            is_user_tier=(tier_key == "over_80m"),
            time_1m_sp=t("瞬间完成", "Instant"),
        ),
    ]
    if small_inj_p is not None and float(small_inj_p) > 0:
        tier_small_sp = {
            "under_5m": 100_000,
            "5m_50m": 80_000,
            "50m_80m": 60_000,
            "over_80m": 30_000,
        }[tier_key]
        sp_cost_table.append(
            _sp_row(
                t(
                    f"小型技能注入器（{tier_small_sp // 10_000}万SP 档）",
                    f"Small Skill Injector ({tier_small_sp // 1_000}k SP tier)",
                ),
                tier_small_sp,
                float(small_inj_p),
                t("等价 1/5 大脑浆", "Equivalent to 1/5 of a large injector"),
                is_user_tier=True,
                time_1m_sp=t("瞬间完成", "Instant"),
            )
        )

    for acc in list(base.get("_raw_accelerators") or []):
        aname = str(acc.get("name") or "")
        aen = str(acc.get("en_name") or "")
        asell = float(acc.get("sell_price") or 0.0)
        if asell <= 0:
            continue
        specs = _estimate_accelerator_specs(aname) or _estimate_accelerator_specs(aen)
        disp_name = pick_item_name(aname, aen) or aname
        accel_time_1m = "—"
        if specs is not None:
            bonus, hours = specs
            sp_gain = int(round(90.0 * bonus * hours * (1.0 + 0.2 * bio)))
            note = t(
                f"+{bonus}属性 · {int(hours)}h × 生物学Lv{bio}",
                f"+{bonus} attribute · {int(hours)}h × Biology Lv{bio}",
            )
            if sp_gain > 0:
                accel_days = 1_000_000.0 / sp_gain * hours * (1.0 + 0.2 * bio) / 24.0
                accel_cnt = math.ceil(1_000_000.0 / sp_gain)
                accel_time_1m = t(
                    f"约 {accel_days:.1f} 天（需 {accel_cnt} 颗）",
                    f"About {accel_days:.1f} days ({accel_cnt} needed)",
                )
        else:
            sp_gain = None
            note = t(
                "当前吉他卖价（收益取决于生物技能）",
                "Current Jita sell price (returns depend on Biology skill)",
            )
        sp_cost_table.append(_sp_row(disp_name, sp_gain, asell, note, time_1m_sp=accel_time_1m))

    sp_cost_table.sort(
        key=lambda r: (
            0 if r["isk_per_100k_sp"] is not None else 1,
            float(r["isk_per_100k_sp"]) if r["isk_per_100k_sp"] is not None else float("inf"),
        )
    )
    for row in sp_cost_table:
        if row["isk_per_100k_sp"] is not None:
            row["recommended"] = True
            break

    all_dates = list(raw_series.get("dates") or [])
    all_plex = list(raw_series.get("plex") or [])
    all_ext = list(raw_series.get("extractor") or [])
    all_inj = list(raw_series.get("injector") or [])
    all_candles = list(raw_series.get("plex_candles") or [])

    if all_dates and target_days < max_days:
        try:
            anchor_d = date.fromisoformat(str(all_dates[-1])[:10])
            cutoff = (anchor_d - timedelta(days=max(1, target_days) - 1)).isoformat()
            keep_idx = [i for i, d in enumerate(all_dates) if str(d)[:10] >= cutoff]
        except Exception:
            keep_idx = list(range(max(0, len(all_dates) - target_days), len(all_dates)))
        dates = [all_dates[i] for i in keep_idx]
        plex_vals = [all_plex[i] if i < len(all_plex) else None for i in keep_idx]
        ext_vals = [all_ext[i] if i < len(all_ext) else None for i in keep_idx]
        inj_vals = [all_inj[i] if i < len(all_inj) else None for i in keep_idx]
        cutoff_d = dates[0] if dates else ""
        plex_candles = [c for c in all_candles if str(c.get("date") or "")[:10] >= cutoff_d]
    else:
        dates = all_dates
        plex_vals = all_plex
        ext_vals = all_ext
        inj_vals = all_inj
        plex_candles = all_candles

    plex_series: list[float | None] = []
    brain_spread_series: list[float | None] = []
    brain_profit_bars: list[float] = []
    brain_margin_series: list[float] = []
    for pv, ep, ip in zip(plex_vals, ext_vals, inj_vals, strict=False):
        plex_series.append(round(float(pv), 2) if pv is not None else None)
        if ep is not None and ip is not None and float(ep) > 0:
            ep_cost = float(ep) * (1.0 + broker_rate) if mode_key == "dual_order" else float(ep)
            spread = round(float(ip) * (1.0 - tax_rate - broker_rate) - ep_cost, 2)
            brain_spread_series.append(spread)
            brain_profit_bars.append(spread)
            brain_margin_series.append(round(spread / ep_cost * 100.0, 2) if ep_cost > 0 else 0.0)
        else:
            brain_spread_series.append(None)
            brain_profit_bars.append(0.0)
            brain_margin_series.append(0.0)

    omega_100k = float(omega_row["isk_per_100k_sp"]) if omega_row.get("isk_per_100k_sp") else None
    for row in sp_cost_table:
        v100k = row.get("isk_per_100k_sp")
        row["isk_per_10k_sp"] = round(float(v100k) / 10.0, 2) if v100k is not None else None
        if v100k is not None and omega_100k and omega_100k > 0:
            row["premium_vs_omega_pct"] = round((float(v100k) / omega_100k - 1.0) * 100.0, 1)
        else:
            row["premium_vs_omega_pct"] = None

    brain_monthly_gross_series: list[float | None] = []
    brain_monthly_net_series: list[float | None] = []
    for pv, sp_diff in zip(plex_series, brain_spread_series, strict=False):
        if sp_diff is not None:
            mg = round(float(sp_diff) * monthly_extractions, 2)
            brain_monthly_gross_series.append(mg)
            if pv is not None:
                brain_monthly_net_series.append(round(mg - float(pv) * m_plex, 2))
            else:
                brain_monthly_net_series.append(None)
        else:
            brain_monthly_gross_series.append(None)
            brain_monthly_net_series.append(None)

    valid_plex_365 = [float(x) for x in all_plex if x is not None and float(x) > 0]
    valid_plex_90 = valid_plex_365[-90:] if len(valid_plex_365) > 90 else valid_plex_365
    plex_pct_365 = (
        round(sum(1 for x in valid_plex_365 if x <= float(plex_p)) / len(valid_plex_365) * 100.0, 1)
        if (plex_p and valid_plex_365)
        else None
    )
    plex_pct_90 = (
        round(sum(1 for x in valid_plex_90 if x <= float(plex_p)) / len(valid_plex_90) * 100.0, 1)
        if (plex_p and valid_plex_90)
        else None
    )

    out = dict(base)
    out.update(
        {
            "days": target_days,
            "brain_net_profit": brain_profit,
            "brain_margin_pct": brain_margin,
            "omega_monthly_isk": omega_monthly_isk,
            "skill_farm_monthly_net": skill_farm_monthly_net,
            "single_slot_monthly_gross": single_slot_monthly_gross,
            "breakeven_plex_isk": breakeven_plex_isk,
            "breakeven_plex_500": breakeven_plex_500,
            "price_basis_text": price_basis_text,
            "training_profile": training_profile,
            "sp_cost_table": sp_cost_table,
            "sales_tax_pct": tax_pct,
            "dates": dates,
            "plex_series": plex_series,
            "plex_pct_90d": plex_pct_90,
            "plex_pct_365d": plex_pct_365,
            "plex_low_365d": round(min(valid_plex_365), 2) if valid_plex_365 else None,
            "plex_high_365d": round(max(valid_plex_365), 2) if valid_plex_365 else None,
            "brain_spread_series": brain_spread_series,
            "brain_monthly_gross_series": brain_monthly_gross_series,
            "brain_monthly_net_series": brain_monthly_net_series,
            "brain_profit_bars": brain_profit_bars,
            "brain_margin_series": brain_margin_series,
            "plex_candles": plex_candles,
        }
    )
    return out
