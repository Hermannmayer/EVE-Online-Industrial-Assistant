"""市场经济晴雨表模块：脑部加速器规格、训练画像与经济晴雨表计算/重算。

由 `services/market_chain_service.py` 拆分而来，依赖 `services.market.market_chain_core`。
"""

from __future__ import annotations

import math
import threading
from datetime import UTC, date, datetime, timedelta
from typing import Any

from core.logger import log
from services.infra.database_manager import get_db
from services.infra.name_resolver import pick_item_name
from services.market.market_chain_core import (
    JITA_RID,
    PLEX_REGION_ID,
    PLEX_TYPE_ID,
    SKILL_EXTRACTOR_TYPE_ID,
    SKILL_INJECTOR_TYPE_ID,
    SMALL_INJECTOR_TYPE_ID,
    _build_candles,
    _latest_history_date,
    _pct_change_from_series,
    _table_exists,
    _table_exists_in,
)

#: 脑部加速器属性加成与基础时长查找表（匹配项按顺序由高到低优先）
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


_ACCEL_TYPE_LOCK = threading.Lock()
_ACCEL_TYPE_CACHE: list[tuple[int, str, str]] | None = None


def _get_cached_accelerator_types(conn) -> list[tuple[int, str, str]]:
    """进程级缓存脑部加速器 type_id，避免每次查询对 4.5 万行 ref.item 做全表扫。"""
    global _ACCEL_TYPE_CACHE
    with _ACCEL_TYPE_LOCK:
        if _ACCEL_TYPE_CACHE is not None:
            return list(_ACCEL_TYPE_CACHE)
    rows: list[tuple[int, str, str]] = []
    try:
        if _table_exists_in(conn, "ref", "item"):
            for tid, zh, en in conn.execute(
                "SELECT type_id, COALESCE(NULLIF(zh_name, ''), NULLIF(en_name, ''), CAST(type_id AS TEXT)), COALESCE(en_name, '') "
                "FROM ref.item WHERE zh_name LIKE '%脑部加速器%' OR en_name LIKE '%Cerebral Accelerator%' LIMIT 20"
            ).fetchall():
                rows.append((int(tid), str(zh), str(en)))
    except Exception:
        log.debug("查询脑部加速器类型列表失败", exc_info=True)
    with _ACCEL_TYPE_LOCK:
        _ACCEL_TYPE_CACHE = rows
        return list(rows)


def get_economic_barometer(
    region_id: int = JITA_RID,
    days: int = 365,
    remap_mode: str = "optimal",
    implant_bonus: int = 5,
    biology_level: int = 5,
    sp_tier: str = "50m_80m",
    sales_tax_pct: float | None = None,
    monthly_plex: float = 500.0,
    _db=None,
) -> dict[str, Any]:
    """宏观晴雨表：PLEX、技能提取器、技能注入器、Omega 月卡与真实 EVE 技能点经济学模型。"""
    from core.eve_formulas import SALES_TAX_BASE
    from services.infra.ui_text import text as t

    tax_pct = float(SALES_TAX_BASE) if sales_tax_pct is None else max(0.0, float(sales_tax_pct))
    tax_rate = tax_pct / 100.0
    m_plex = max(50.0, min(1000.0, float(monthly_plex)))
    price_basis_text = t(
        f"脑抽/脑浆按吉他历史均价（无历史时回退实时卖价）· 销售税 {tax_pct:.2f}% · 基准 {int(m_plex)} PLEX/月",
        f"Extractors/injectors use Jita historical averages (falling back to live sell prices) · "
        f"sales tax {tax_pct:.2f}% · baseline {int(m_plex)} PLEX/month",
    )
    conn_mgr = _db or get_db()

    remap_raw = str(remap_mode or "").strip().lower()
    remap_key = "balanced" if remap_raw in ("balanced", "unremapped") else "optimal"
    prim, sec = (20, 20) if remap_key == "balanced" else (27, 21)
    imp = max(0, min(5, int(implant_bonus)))
    bio = max(0, min(5, int(biology_level)))
    tier_key = str(sp_tier or "50m_80m").strip().lower()
    tier_alias = {"lt5m": "under_5m", "lt_5m": "under_5m", "gt80m": "over_80m", "gt_80m": "over_80m"}
    tier_key = tier_alias.get(tier_key, tier_key)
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

    def _mp_fallback_price(conn, tid: int, rids: tuple[int, ...]) -> float | None:
        if not _table_exists(conn, "market_prices"):
            return None
        for rid in rids:
            row = conn.execute(
                "SELECT sell_price, buy_price FROM market_prices WHERE region_id = ? AND type_id = ?",
                (rid, tid),
            ).fetchone()
            if not row:
                continue
            sell_v = float(row[0] or 0.0)
            buy_v = float(row[1] or 0.0)
            if sell_v > 0:
                return round(sell_v, 2)
            if buy_v > 0:
                return round(buy_v, 2)
        return None

    def _sp_cost_row(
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

    with conn_mgr.connect("mkt", "ref") as conn:
        has_history = _table_exists(conn, "price_history")
        has_mp = _table_exists(conn, "market_prices")
        if not has_history and not has_mp:
            return {
                "region_id": region_id,
                "days": days,
                "plex_price": None,
                "plex_chg_7d": None,
                "extractor_price": None,
                "extractor_chg_7d": None,
                "injector_price": None,
                "injector_chg_7d": None,
                "small_injector_price": None,
                "brain_net_profit": None,
                "brain_margin_pct": None,
                "omega_monthly_isk": None,
                "skill_farm_monthly_net": None,
                "single_slot_monthly_gross": None,
                "breakeven_plex_isk": None,
                "breakeven_plex_500": None,
                "price_basis_text": price_basis_text,
                "training_profile": training_profile,
                "sp_cost_table": [],
                "sales_tax_pct": tax_pct,
                "dates": [],
                "plex_series": [],
                "brain_spread_series": [],
                "brain_profit_bars": [],
                "brain_margin_series": [],
                "plex_candles": [],
            }

        utc_today = datetime.now(UTC).date()
        anchor = (
            (_latest_history_date(conn, region_id) or _latest_history_date(conn, PLEX_REGION_ID) or utc_today)
            if has_history
            else utc_today
        )
        start_s = (anchor - timedelta(days=max(1, int(days)) - 1)).isoformat()
        end_s = anchor.isoformat()

        tids = (PLEX_TYPE_ID, SKILL_EXTRACTOR_TYPE_ID, SKILL_INJECTOR_TYPE_ID, SMALL_INJECTOR_TYPE_ID)
        ph = ",".join("?" * len(tids))
        series_map: dict[int, dict[str, float]] = {tid: {} for tid in tids}
        plex_rows: list[tuple[Any, ...]] = []
        if has_history:
            for tid, day, avg, high, low, vol, cnt in conn.execute(
                f"""SELECT type_id, date, average, highest, lowest, volume, order_count
                    FROM price_history
                    WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                    ORDER BY date""",
                (region_id, *tids, start_s, end_s),
            ).fetchall():
                tid_i = int(tid)
                series_map[tid_i][str(day)[:10]] = float(avg)
                if tid_i == PLEX_TYPE_ID:
                    plex_rows.append((day, avg, high, low, vol, cnt))

            # PLEX 2025-07 起迁移至 Global PLEX Market (19000001)
            if not plex_rows and region_id != PLEX_REGION_ID:
                for day, avg, high, low, vol, cnt in conn.execute(
                    """SELECT date, average, highest, lowest, volume, order_count
                       FROM price_history
                       WHERE region_id = ? AND type_id = ? AND date BETWEEN ? AND ? AND average > 0
                       ORDER BY date""",
                    (PLEX_REGION_ID, PLEX_TYPE_ID, start_s, end_s),
                ).fetchall():
                    series_map[PLEX_TYPE_ID][str(day)[:10]] = float(avg)
                    plex_rows.append((day, avg, high, low, vol, cnt))

        plex_candles = _build_candles(plex_rows)

        def _latest(tid: int) -> float | None:
            s = series_map.get(tid, {})
            if s:
                return round(s[max(s.keys())], 2)
            rids = (
                (region_id, PLEX_REGION_ID) if (tid == PLEX_TYPE_ID and region_id != PLEX_REGION_ID) else (region_id,)
            )
            return _mp_fallback_price(conn, tid, rids)

        plex_p = _latest(PLEX_TYPE_ID)
        ext_p = _latest(SKILL_EXTRACTOR_TYPE_ID)
        inj_p = _latest(SKILL_INJECTOR_TYPE_ID)
        small_inj_p = _latest(SMALL_INJECTOR_TYPE_ID)

        brain_profit: float | None = None
        brain_margin: float | None = None
        if ext_p is not None and inj_p is not None and ext_p > 0:
            brain_profit = round(inj_p * (1.0 - tax_rate) - ext_p, 2)
            brain_margin = round(brain_profit / ext_p * 100.0, 2)

        omega_monthly_isk: float | None = round(m_plex * plex_p, 2) if plex_p is not None else None
        single_slot_monthly_gross: float | None = (
            round(monthly_extractions * brain_profit, 2) if brain_profit is not None else None
        )
        breakeven_plex_isk: float | None = (
            round(single_slot_monthly_gross / m_plex, 2) if single_slot_monthly_gross is not None else None
        )
        breakeven_plex_500: float | None = (
            round(single_slot_monthly_gross / 500.0, 2) if single_slot_monthly_gross is not None else None
        )
        skill_farm_monthly_net: float | None = (
            round(single_slot_monthly_gross - omega_monthly_isk, 2)
            if (single_slot_monthly_gross is not None and omega_monthly_isk is not None)
            else None
        )

        remap_label = (
            t("优化洗点 27/21", "Optimized remap 27/21")
            if remap_key == "optimal"
            else t("均衡属性 20/20", "Balanced attributes 20/20")
        )
        omega_time_1m = t(
            f"约 {1_000_000.0 / sp_per_hour / 24.0:.1f} 天",
            f"About {1_000_000.0 / sp_per_hour / 24.0:.1f} days",
        )
        sp_cost_table: list[dict[str, Any]] = [
            _sp_cost_row(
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
            ),
            _sp_cost_row(
                t("大型技能注入器（50万SP 档，<500万SP）", "Large Skill Injector (500k SP tier, <5M SP)"),
                500_000,
                inj_p,
                t("新号无衰减", "No decay on new characters"),
                is_user_tier=(tier_key == "under_5m"),
                time_1m_sp=t("瞬间完成", "Instant"),
            ),
            _sp_cost_row(
                t("大型技能注入器（40万SP 档，500万~5000万SP）", "Large Skill Injector (400k SP tier, 5M–50M SP)"),
                400_000,
                inj_p,
                t("常规主力号", "Regular main character"),
                is_user_tier=(tier_key == "5m_50m"),
                time_1m_sp=t("瞬间完成", "Instant"),
            ),
            _sp_cost_row(
                t("大型技能注入器（30万SP 档，5000万~8000万SP）", "Large Skill Injector (300k SP tier, 50M–80M SP)"),
                300_000,
                inj_p,
                t("进阶老号", "Advanced older character"),
                is_user_tier=(tier_key == "50m_80m"),
                time_1m_sp=t("瞬间完成", "Instant"),
            ),
            _sp_cost_row(
                t("大型技能注入器（15万SP 档，>8000万SP）", "Large Skill Injector (150k SP tier, >80M SP)"),
                150_000,
                inj_p,
                t("老号重衰减", "Heavy decay on old characters"),
                is_user_tier=(tier_key == "over_80m"),
                time_1m_sp=t("瞬间完成", "Instant"),
            ),
        ]
        if small_inj_p is not None and small_inj_p > 0:
            tier_small_sp = {
                "under_5m": 100_000,
                "5m_50m": 80_000,
                "50m_80m": 60_000,
                "over_80m": 30_000,
            }[tier_key]
            sp_cost_table.append(
                _sp_cost_row(
                    t(
                        f"小型技能注入器（{tier_small_sp // 10_000}万SP 档）",
                        f"Small Skill Injector ({tier_small_sp // 1_000}k SP tier)",
                    ),
                    tier_small_sp,
                    small_inj_p,
                    t("等价 1/5 大脑浆", "Equivalent to 1/5 of a large injector"),
                    is_user_tier=True,
                    time_1m_sp=t("瞬间完成", "Instant"),
                )
            )

        raw_accelerators: list[dict[str, Any]] = []
        if has_mp:
            try:
                cached_acc = _get_cached_accelerator_types(conn)
                accel_rows: list[tuple[int, str, str, float]] = []
                if cached_acc:
                    acc_map = {t[0]: (t[1], t[2]) for t in cached_acc}
                    aph = ",".join("?" * len(acc_map))
                    for atid, asell in conn.execute(
                        f"""SELECT type_id, sell_price FROM market_prices
                            WHERE region_id = ? AND type_id IN ({aph}) AND sell_price > 0
                            LIMIT 25""",
                        (region_id, *acc_map.keys()),
                    ).fetchall():
                        nm, en = acc_map[int(atid)]
                        accel_rows.append((int(atid), nm, en, float(asell)))
                scored_accel: list[tuple[int, float, dict[str, Any], dict[str, Any]]] = []
                for _atid, aname, aen, asell in accel_rows:
                    specs = _estimate_accelerator_specs(str(aname)) or _estimate_accelerator_specs(str(aen))
                    disp_name = pick_item_name(aname, aen) or str(aname)
                    accel_time_1m = "—"
                    isk_per_10k_sp: float | None = None
                    if specs is not None:
                        bonus, hours = specs
                        sp_gain = int(round(90.0 * bonus * hours * (1.0 + 0.2 * bio)))
                        note = t(
                            f"+{bonus}属性 · {int(hours)}h × 生物学Lv{bio}",
                            f"+{bonus} attribute · {int(hours)}h × Biology Lv{bio}",
                        )
                        if sp_gain > 0:
                            isk_per_10k_sp = float(asell) / (sp_gain / 10_000.0)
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
                    raw_item = {
                        "type_id": int(_atid),
                        "name": disp_name,
                        "en_name": str(aen),
                        "sell_price": float(asell),
                        "isk_per_10k_sp": round(isk_per_10k_sp, 2) if isk_per_10k_sp is not None else None,
                    }
                    sp_row = _sp_cost_row(
                        disp_name,
                        sp_gain,
                        float(asell),
                        note,
                        time_1m_sp=accel_time_1m,
                    )
                    scored_accel.append(
                        (
                            0 if isk_per_10k_sp is not None else 1,
                            isk_per_10k_sp if isk_per_10k_sp is not None else float(asell),
                            raw_item,
                            sp_row,
                        )
                    )
                scored_accel.sort(key=lambda item: (item[0], item[1]))
                for _rank_g, _rank_v, raw_item, sp_row in scored_accel[:8]:
                    raw_accelerators.append(raw_item)
                    sp_cost_table.append(sp_row)
            except Exception:
                log.debug("计算脑部加速器 SP 成本表失败 (region_id=%s)", region_id, exc_info=True)

        # 按 ISK / 10万SP 升序排序（无值放末尾），并标记最划算行 recommended=True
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

        dates = sorted({d for s in series_map.values() for d in s})
        plex_series: list[float | None] = []
        brain_spread_series: list[float | None] = []
        brain_profit_bars: list[float] = []
        brain_margin_series: list[float] = []
        for d in dates:
            plex_series.append(round(series_map[PLEX_TYPE_ID][d], 2) if d in series_map[PLEX_TYPE_ID] else None)
            ep = series_map[SKILL_EXTRACTOR_TYPE_ID].get(d)
            ip = series_map[SKILL_INJECTOR_TYPE_ID].get(d)
            if ep is not None and ip is not None and ep > 0:
                spread = round(ip * (1.0 - tax_rate) - ep, 2)
                brain_spread_series.append(spread)
                brain_profit_bars.append(spread)
                brain_margin_series.append(round(spread / ep * 100.0, 2))
            else:
                brain_spread_series.append(None)
                brain_profit_bars.append(0.0)
                brain_margin_series.append(0.0)

        return {
            "region_id": region_id,
            "days": days,
            "plex_price": plex_p,
            "plex_chg_7d": _pct_change_from_series(series_map[PLEX_TYPE_ID], anchor, 7),
            "extractor_price": ext_p,
            "extractor_chg_7d": _pct_change_from_series(series_map[SKILL_EXTRACTOR_TYPE_ID], anchor, 7),
            "injector_price": inj_p,
            "injector_chg_7d": _pct_change_from_series(series_map[SKILL_INJECTOR_TYPE_ID], anchor, 7),
            "small_injector_price": small_inj_p,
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
            "brain_spread_series": brain_spread_series,
            "brain_profit_bars": brain_profit_bars,
            "brain_margin_series": brain_margin_series,
            "plex_candles": plex_candles,
            "_raw_accelerators": raw_accelerators,
            "_raw_series": {
                "dates": dates,
                "plex": [series_map[PLEX_TYPE_ID].get(d) for d in dates],
                "extractor": [series_map[SKILL_EXTRACTOR_TYPE_ID].get(d) for d in dates],
                "injector": [series_map[SKILL_INJECTOR_TYPE_ID].get(d) for d in dates],
                "plex_candles": plex_candles,
                "max_days": int(days),
            },
        }


def recompute_economic_barometer_in_memory(
    base: dict[str, Any],
    *,
    days: int | None = None,
    remap_mode: str = "optimal",
    implant_bonus: int = 5,
    biology_level: int = 5,
    sp_tier: str = "50m_80m",
    sales_tax_pct: float | None = None,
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
    tax_rate = tax_pct / 100.0
    m_plex = max(50.0, min(1000.0, float(monthly_plex)))
    price_basis_text = t(
        f"脑抽/脑浆按吉他历史均价（无历史时回退实时卖价）· 销售税 {tax_pct:.2f}% · 基准 {int(m_plex)} PLEX/月",
        f"Extractors/injectors use Jita historical averages (falling back to live sell prices) · "
        f"sales tax {tax_pct:.2f}% · baseline {int(m_plex)} PLEX/month",
    )

    remap_raw = str(remap_mode or "").strip().lower()
    remap_key = "balanced" if remap_raw in ("balanced", "unremapped") else "optimal"
    prim, sec = (20, 20) if remap_key == "balanced" else (27, 21)
    imp = max(0, min(5, int(implant_bonus)))
    bio = max(0, min(5, int(biology_level)))
    tier_key = str(sp_tier or "50m_80m").strip().lower()
    tier_key = {"lt5m": "under_5m", "lt_5m": "under_5m", "gt80m": "over_80m", "gt_80m": "over_80m"}.get(
        tier_key, tier_key
    )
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
        brain_profit = round(float(inj_p) * (1.0 - tax_rate) - float(ext_p), 2)
        brain_margin = round(brain_profit / float(ext_p) * 100.0, 2)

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
            spread = round(float(ip) * (1.0 - tax_rate) - float(ep), 2)
            brain_spread_series.append(spread)
            brain_profit_bars.append(spread)
            brain_margin_series.append(round(spread / float(ep) * 100.0, 2))
        else:
            brain_spread_series.append(None)
            brain_profit_bars.append(0.0)
            brain_margin_series.append(0.0)

    # 计算每行相比月卡自然训练的溢价百分比 + 折合 ISK/万SP
    omega_100k = float(omega_row["isk_per_100k_sp"]) if omega_row.get("isk_per_100k_sp") else None
    for row in sp_cost_table:
        v100k = row.get("isk_per_100k_sp")
        row["isk_per_10k_sp"] = round(float(v100k) / 10.0, 2) if v100k is not None else None
        if v100k is not None and omega_100k and omega_100k > 0:
            row["premium_vs_omega_pct"] = round((float(v100k) / omega_100k - 1.0) * 100.0, 1)
        else:
            row["premium_vs_omega_pct"] = None

    # 计算单号月毛利 & 单号月净利序列（按月卡 PLEX 成本）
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

    # PLEX 90d / 365d 历史价格分位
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


def clear_accel_type_cache() -> None:
    """清空脑部加速器类型缓存（同步新行情后调用）。"""
    global _ACCEL_TYPE_CACHE
    with _ACCEL_TYPE_LOCK:
        _ACCEL_TYPE_CACHE = None
