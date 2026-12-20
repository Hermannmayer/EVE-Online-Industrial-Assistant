"""市场大盘 — 经济晴雨表（PLEX / 脑浆 / 月卡 / 技能农场）子域装配逻辑。

从 `market_pulse_bridge.py` 拆出，降低主桥接器体积与耦合度。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core.logger import log
from ui_qml.bridge.market_pulse_formatters import (
    _DASH,
    _EMPTY_BAROMETER,
    _SERIES_TOKENS,
    _as_float,
    _calc_sales_tax_pct,
    _calc_training_profile_defaults,
    _chg_token,
    _contrast_color,
    _format_sp_cost_row,
    _isk_compact,
    _num,
    _pct,
    _short_date,
)

__all__ = [
    "apply_barometer_state",
    "rebuild_brain_chart_series_state",
]


def rebuild_brain_chart_series_state(bridge: Any) -> None:
    """按当前 `_brain_chart_mode` 与 `_sp_char_count` 重建脑浆收益折线序列。"""
    raw_map = getattr(bridge, "_brain_chart_series_raw", None) or {}
    tube = list(raw_map.get("tube") or [])
    mg = list(raw_map.get("monthly_gross") or [])
    mn = list(raw_map.get("monthly_net") or [])
    mult = max(1, int(getattr(bridge, "_sp_char_count", 1)))
    mode = str(getattr(bridge, "_brain_chart_mode", "tube") or "tube")

    if mode == "monthly_net" and mn:
        vals = [round((float(_as_float(v) or 0.0) * mult) / 1e6, 2) for v in mn]
        lbl = f"{mult}号月净利 (扣月卡, M ISK)" if mult > 1 else "单号月净利 (扣月卡, M ISK)"
        tok = "ACCENT_CYAN"
    elif mode == "monthly_gross" and mg:
        vals = [round((float(_as_float(v) or 0.0) * mult) / 1e6, 2) for v in mg]
        lbl = f"{mult}号月拔脑毛利 (M ISK)" if mult > 1 else "单号月拔脑毛利 (M ISK)"
        tok = "ACCENT_YELLOW"
    else:
        vals = [round(float(_as_float(v) or 0.0) / 1e6, 2) for v in tube]
        lbl = "单管扣税净利 (M ISK)"
        tok = "ACCENT_GREEN"

    series = (
        [
            {
                "label": lbl,
                "color": _contrast_color(tok),
                "points": [{"x": i, "y": y} for i, y in enumerate(vals)],
            }
        ]
        if vals
        else []
    )
    baro = dict(getattr(bridge, "_barometer", None) or _EMPTY_BAROMETER)
    baro["brainProfitSeries"] = series
    bridge._barometer = baro


def apply_barometer_state(
    bridge: Any,
    raw: dict[str, Any],
    *,
    chain_service_fn: Callable[[], Any],
    update_cache: bool = True,
) -> None:
    """将后端经济晴雨表原始数据装配到 `bridge._barometer` 与 `_brain_chart_series_raw`。"""
    if update_cache and isinstance(raw, dict) and raw.get("_raw_series"):
        bridge._raw_barometer_cache = dict(raw)
        try:
            recompute_fn = getattr(chain_service_fn(), "recompute_economic_barometer_in_memory", None)
            if callable(recompute_fn):
                sliced = recompute_fn(
                    bridge._raw_barometer_cache,
                    days=bridge._barometer_days,
                    remap_mode=bridge._sp_remap_mode,
                    implant_bonus=bridge._sp_implant_bonus,
                    biology_level=bridge._sp_biology_level,
                    sp_tier=bridge._sp_tier,
                    sales_tax_pct=_calc_sales_tax_pct(bridge._tax_accounting),
                    monthly_plex=bridge._sp_monthly_plex,
                )
                if isinstance(sliced, dict) and sliced:
                    raw = sliced
        except Exception:
            log.debug("按窗口切片经济晴雨表失败，退回原数据", exc_info=True)

    if not raw:
        bridge._barometer = dict(_EMPTY_BAROMETER)
        return

    spread_series: list[dict[str, Any]] = []
    raw_series = list(raw.get("series") or [])
    if raw_series:
        for idx, s in enumerate(raw_series):
            pts = [
                {"x": i, "y": float(_as_float(p.get("y") if "y" in p else p.get("value")) or 0.0)}
                for i, p in enumerate(s.get("points") or [])
            ]
            tok = str(s.get("color") or s.get("token") or _SERIES_TOKENS[idx % len(_SERIES_TOKENS)])
            spread_series.append(
                {
                    "label": str(s.get("label") or f"指标 {idx + 1}"),
                    "color": _contrast_color(tok),
                    "points": pts,
                    "note": str(s.get("note") or ""),
                }
            )
    else:
        plex_seq = list(raw.get("plex_series") or [])
        if plex_seq:
            spread_series.append(
                {
                    "label": "PLEX 均价",
                    "color": _contrast_color("PRIMARY"),
                    "points": [{"x": i, "y": float(v)} for i, v in enumerate(plex_seq) if v is not None],
                    "note": "",
                }
            )

    plex_p = _as_float(raw.get("plex_price") if "plex_price" in raw else raw.get("plexPrice"))
    ext_p = _as_float(raw.get("extractor_price") if "extractor_price" in raw else raw.get("extractorPrice"))
    inj_p = _as_float(raw.get("injector_price") if "injector_price" in raw else raw.get("injectorPrice"))
    plex_chg1 = raw.get("plex_chg1") if "plex_chg1" in raw else raw.get("plexChg1")
    plex_chg7 = (
        raw.get("plex_chg_7d")
        if "plex_chg_7d" in raw
        else (raw.get("plex_chg7") if "plex_chg7" in raw else raw.get("plexChg7"))
    )
    inj_chg7 = (
        raw.get("injector_chg_7d")
        if "injector_chg_7d" in raw
        else (raw.get("injector_chg7") if "injector_chg7" in raw else raw.get("injectorChg7"))
    )
    ext_chg7 = (
        raw.get("extractor_chg_7d")
        if "extractor_chg_7d" in raw
        else (raw.get("extractor_chg7") if "extractor_chg7" in raw else raw.get("extractorChg7"))
    )
    net_yield = _as_float(
        raw.get("brain_net_profit")
        if "brain_net_profit" in raw
        else (raw.get("net_yield") if "net_yield" in raw else raw.get("netYield"))
    )

    omega_val = _as_float(
        raw.get("omega_monthly_isk")
        if "omega_monthly_isk" in raw
        else (raw.get("omega_monthly_cost") if "omega_monthly_cost" in raw else raw.get("omegaMonthlyCost"))
    )
    if omega_val is None and plex_p is not None and plex_p > 0:
        omega_val = plex_p * float(bridge._sp_monthly_plex or 500.0)
    omega_text = str(raw.get("omegaMonthlyText") or "").strip()
    if not omega_text:
        omega_text = f"{_isk_compact(omega_val)} ISK" if omega_val is not None else _DASH

    farm_val = _as_float(
        raw.get("skill_farm_monthly_net")
        if "skill_farm_monthly_net" in raw
        else (raw.get("skill_farm_net") if "skill_farm_net" in raw else raw.get("skillFarmNet"))
    )
    if farm_val is None and net_yield is not None and omega_val is not None:
        farm_val = net_yield * 3.89 - omega_val
    farm_text = str(raw.get("skillFarmNetText") or "").strip()
    if not farm_text:
        if farm_val is not None:
            sign = "+" if farm_val > 0 else ""
            farm_text = f"{sign}{_isk_compact(farm_val)} ISK"
        else:
            farm_text = _DASH
    farm_token = str(raw.get("skillFarmNetToken") or "").strip() or _chg_token(farm_val)

    raw_profile = raw.get("training_profile") or raw.get("trainingProfile") or {}
    if isinstance(raw_profile, dict) and raw_profile:
        imp_raw = _as_float(
            raw_profile.get("implant_bonus") if "implant_bonus" in raw_profile else raw_profile.get("implantBonus")
        )
        bio_raw = _as_float(
            raw_profile.get("biology_level") if "biology_level" in raw_profile else raw_profile.get("biologyLevel")
        )
        default_prof = _calc_training_profile_defaults(
            remap_mode=str(raw_profile.get("remap_mode") or raw_profile.get("remapMode") or bridge._sp_remap_mode),
            implant_bonus=int(imp_raw) if imp_raw is not None else bridge._sp_implant_bonus,
            biology_level=int(bio_raw) if bio_raw is not None else bridge._sp_biology_level,
            sp_tier=str(raw_profile.get("sp_tier") or raw_profile.get("spTier") or bridge._sp_tier),
            monthly_plex=bridge._sp_monthly_plex,
        )
        sp_h = _as_float(raw_profile.get("sp_per_hour") or raw_profile.get("spPerHour"))
        m_sp = _as_float(raw_profile.get("monthly_sp") or raw_profile.get("monthlySp"))
        m_ext = _as_float(raw_profile.get("monthly_extractions") or raw_profile.get("monthlyExtractions"))
        m_plex = _as_float(
            raw_profile.get("monthly_plex") if "monthly_plex" in raw_profile else raw_profile.get("monthlyPlex")
        )
        training_profile = {
            "remapMode": default_prof["remapMode"],
            "implantBonus": default_prof["implantBonus"],
            "biologyLevel": default_prof["biologyLevel"],
            "spTier": default_prof["spTier"],
            "monthlyPlex": float(m_plex) if m_plex is not None and m_plex > 0 else float(bridge._sp_monthly_plex),
            "spPerHourText": str(
                raw_profile.get("spPerHourText")
                or (f"{sp_h:,.0f} SP/h" if sp_h is not None else default_prof["spPerHourText"])
            ),
            "monthlySpText": str(
                raw_profile.get("monthlySpText")
                or (f"{m_sp:,.0f} SP" if m_sp is not None else default_prof["monthlySpText"])
            ),
            "monthlyExtractionsText": str(
                raw_profile.get("monthlyExtractionsText")
                or (f"{m_ext:.2f} 管/月" if m_ext is not None else default_prof["monthlyExtractionsText"])
            ),
        }
    else:
        training_profile = _calc_training_profile_defaults(
            remap_mode=bridge._sp_remap_mode,
            implant_bonus=bridge._sp_implant_bonus,
            biology_level=bridge._sp_biology_level,
            sp_tier=bridge._sp_tier,
            monthly_plex=bridge._sp_monthly_plex,
        )

    raw_sp_table = list(raw.get("sp_cost_table") or raw.get("spCostTable") or [])
    sp_table = [_format_sp_cost_row(r) for r in raw_sp_table if isinstance(r, dict)]
    if not sp_table:
        if omega_val is not None and omega_val > 0:
            sp_table.append(
                _format_sp_cost_row(
                    {
                        "method": "Omega 月卡挂机（基础速率）",
                        "spText": "1,944,000",
                        "priceText": f"{_isk_compact(omega_val)} ISK",
                        "costPer100kText": _isk_compact(omega_val / 19.44),
                        "note": "500 PLEX / 30 天（2,700 SP/h 基准）",
                    }
                )
            )
        if inj_p is not None and inj_p > 0:
            sp_table.append(
                _format_sp_cost_row(
                    {
                        "method": "大型技能注入器（50M–80M）",
                        "spText": "300,000",
                        "priceText": f"{_isk_compact(inj_p)} ISK",
                        "costPer100kText": _isk_compact(inj_p / 3.0),
                        "note": "高技能角色递减档位参考",
                        "isUserTier": bridge._sp_tier == "50m_80m",
                    }
                )
            )
            sp_table.append(
                _format_sp_cost_row(
                    {
                        "method": "大型技能注入器（<5M 新号）",
                        "spText": "500,000",
                        "priceText": f"{_isk_compact(inj_p)} ISK",
                        "costPer100kText": _isk_compact(inj_p / 5.0),
                        "note": "满额 50 万 SP",
                        "isUserTier": bridge._sp_tier == "lt_5m",
                    }
                )
            )

    brain_bars = [
        float(_as_float(v) or 0.0) for v in (raw.get("brain_profit_bars") or raw.get("brainProfitBars") or [])
    ]
    mg_raw = [float(_as_float(v) or 0.0) for v in (raw.get("brain_monthly_gross_series") or [])]
    mn_raw = [float(_as_float(v) or 0.0) for v in (raw.get("brain_monthly_net_series") or [])]
    bridge._brain_chart_series_raw = {
        "tube": brain_bars,
        "monthly_gross": mg_raw,
        "monthly_net": mn_raw,
    }

    single_slot_gross = _as_float(
        raw.get("single_slot_monthly_gross")
        if "single_slot_monthly_gross" in raw
        else raw.get("singleSlotMonthlyGross")
    )
    breakeven_plex = _as_float(
        raw.get("breakeven_plex_isk") if "breakeven_plex_isk" in raw else raw.get("breakevenPlexIsk")
    )
    price_basis_text = str(raw.get("price_basis_text") or raw.get("priceBasisText") or "").strip()
    if not price_basis_text:
        price_basis_text = "Jita 成交均价 / 500 PLEX 月卡" if plex_p is not None else _DASH

    x_labels_raw = raw.get("x_labels") or raw.get("xLabels") or raw.get("dates") or []
    bridge._barometer = {
        "plexPriceText": _num(plex_p),
        "plexChg1Text": _pct(plex_chg1),
        "plexChg1Token": _chg_token(plex_chg1),
        "plexChg7Text": _pct(plex_chg7),
        "plexChg7Token": _chg_token(plex_chg7),
        "omegaMonthlyText": omega_text,
        "injectorPriceText": _num(inj_p),
        "injectorChg7Text": _pct(inj_chg7),
        "injectorChg7Token": _chg_token(inj_chg7),
        "extractorPriceText": _num(ext_p),
        "extractorChg7Text": _pct(ext_chg7),
        "extractorChg7Token": _chg_token(ext_chg7),
        "netYieldText": _isk_compact(net_yield) if net_yield is not None else _DASH,
        "netYieldToken": _chg_token(net_yield),
        "skillFarmNetText": farm_text,
        "skillFarmNetToken": farm_token,
        "singleSlotMonthlyGrossText": (
            f"{_isk_compact(single_slot_gross)} ISK" if single_slot_gross is not None else _DASH
        ),
        "breakevenPlexText": f"{_num(breakeven_plex)} ISK" if breakeven_plex is not None else _DASH,
        "priceBasisText": price_basis_text,
        "spCostTable": sp_table,
        "plexPct90dText": (f"{float(raw['plex_pct_90d']):.0f}%" if raw.get("plex_pct_90d") is not None else _DASH),
        "plexPct365dText": (f"{float(raw['plex_pct_365d']):.0f}%" if raw.get("plex_pct_365d") is not None else _DASH),
        "plexRange365dText": (
            f"{_isk_compact(raw.get('plex_low_365d'))} ~ {_isk_compact(raw.get('plex_high_365d'))}"
            if (raw.get("plex_low_365d") and raw.get("plex_high_365d"))
            else _DASH
        ),
        "trainingProfile": training_profile,
        "spreadSeries": spread_series,
        "brainProfitBars": brain_bars,
        "brainProfitSeries": [],
        "plexCandles": list(raw.get("plex_candles") or raw.get("plexCandles") or []),
        "xLabels": [_short_date(str(d)) for d in x_labels_raw],
        "days": int(_as_float(raw.get("days")) or bridge._barometer_days),
        "note": str(raw.get("note") or f"PLEX / 脑浆提取与月卡成本 · 近 {bridge._barometer_days} 天"),
    }
    rebuild_brain_chart_series_state(bridge)
