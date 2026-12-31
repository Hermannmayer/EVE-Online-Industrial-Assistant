"""AI 简报市场快照各板块只读采集器（宏观产业链、晴雨表、LP、关注列表、机库与候选标的）。"""

from __future__ import annotations

import math
from typing import Any

from core.logger import log
from services.ai import ai_brief_repo
from services.storage import inventory_manager


def _collect_chains(region_id: int) -> list[dict[str, Any]]:
    from services.market import market_chain_service

    if not hasattr(market_chain_service, "get_dynamic_chains"):
        return []
    raw_chains = list(market_chain_service.get_dynamic_chains(region_id=region_id) or [])
    return [
        {
            "key": str(c.get("key") or ""),
            "name": str(c.get("name") or c.get("label") or ""),
            "spread_7d": c.get("spread_7d") if "spread_7d" in c else c.get("spread7d"),
            "spread_30d": c.get("spread_30d") if "spread_30d" in c else c.get("spread30d"),
            "daily_isk_turnover": c.get("daily_isk_turnover") if "daily_isk_turnover" in c else c.get("turnover"),
            "product_chg_7d": c.get("product_chg_7d") if "product_chg_7d" in c else c.get("output_chg7"),
            "cost_chg_7d": c.get("cost_chg_7d") if "cost_chg_7d" in c else c.get("input_chg7"),
            "top_movers": [
                {
                    "typeId": int(m.get("typeId") or m.get("type_id") or 0),
                    "name": str(m.get("name") or ""),
                    "role": str(m.get("role") or "product"),
                    "chg_7d": m.get("chg_7d") if "chg_7d" in m else m.get("chg"),
                    "daily_isk": m.get("daily_isk")
                    if "daily_isk" in m
                    else (m.get("dailyIsk") if "dailyIsk" in m else m.get("turnover")),
                }
                for m in list(c.get("top_movers") or [])[:3]
                if isinstance(m, dict)
            ],
        }
        for c in raw_chains[:6]
        if isinstance(c, dict)
    ]


def _collect_barometer(region_id: int) -> dict[str, Any]:
    from services.market import market_chain_service

    if not hasattr(market_chain_service, "get_economic_barometer"):
        return {}
    raw_baro = dict(market_chain_service.get_economic_barometer(region_id=region_id, days=180) or {})
    sp_table_raw = list(raw_baro.get("sp_cost_table") or raw_baro.get("spCostTable") or [])
    return {
        "plex_price": raw_baro.get("plex_price") or raw_baro.get("plexPrice"),
        "plex_chg_7d": raw_baro.get("plex_chg_7d") if "plex_chg_7d" in raw_baro else raw_baro.get("plex_chg7"),
        "extractor_price": raw_baro.get("extractor_price")
        if "extractor_price" in raw_baro
        else raw_baro.get("extractorPrice"),
        "injector_price": raw_baro.get("injector_price")
        if "injector_price" in raw_baro
        else raw_baro.get("injectorPrice"),
        "breakeven_plex_isk": raw_baro.get("breakeven_plex_isk")
        if "breakeven_plex_isk" in raw_baro
        else raw_baro.get("breakevenPlexIsk"),
        "brain_net_profit": raw_baro.get("brain_net_profit")
        if "brain_net_profit" in raw_baro
        else raw_baro.get("net_yield"),
        "omega_monthly_isk": raw_baro.get("omega_monthly_isk")
        if "omega_monthly_isk" in raw_baro
        else raw_baro.get("omega_monthly_cost"),
        "skill_farm_monthly_net": raw_baro.get("skill_farm_monthly_net")
        if "skill_farm_monthly_net" in raw_baro
        else raw_baro.get("skill_farm_net"),
        "sp_cost_table": [
            {
                "method": str(r.get("method") or r.get("name") or ""),
                "sp_gain": r.get("sp_gain") or r.get("spGain"),
                "unit_price": r.get("unit_price") or r.get("unitPrice"),
                "isk_per_100k_sp": r.get("isk_per_100k_sp"),
                "cost_1m_sp": r.get("cost_1m_sp") if "cost_1m_sp" in r else r.get("cost1mSp"),
            }
            for r in sp_table_raw[:5]
            if isinstance(r, dict)
        ],
    }


def _lp_liq_score(row: dict[str, Any]) -> float:
    rate = row.get("isk_per_lp") if "isk_per_lp" in row else row.get("iskPerLp")
    daily = row.get("daily_isk_30d") if "daily_isk_30d" in row else row.get("daily_isk")
    try:
        rate_f = float(rate or 0.0)
    except (TypeError, ValueError):
        rate_f = 0.0
    try:
        daily_f = max(0.0, float(daily or 0.0))
    except (TypeError, ValueError):
        daily_f = 0.0
    if rate_f <= 0:
        return -1.0
    return rate_f * math.log1p(daily_f / 1e6 + 1.0)


def collect_market_section(region_id: int) -> dict[str, Any]:
    """收集宏观市场板块（产业链、晴雨表、LP 兑换榜）。"""
    out: dict[str, Any] = {"chains": [], "barometer": {}, "lp_top": []}
    try:
        out["chains"] = _collect_chains(region_id)
        out["barometer"] = _collect_barometer(region_id)
    except Exception:
        log.debug("收集产业链/晴雨表快照失败", exc_info=True)
    try:
        from services.importers import getlpstore

        if hasattr(getlpstore, "get_lp_exchange_rates"):
            try:
                raw_lp = dict(getlpstore.get_lp_exchange_rates(region_id=region_id, limit=0) or {})
            except TypeError:
                raw_lp = dict(getlpstore.get_lp_exchange_rates(region_id=region_id) or {})
            lp_rows = [r for r in list(raw_lp.get("rows") or []) if isinstance(r, dict)]
            reliable_rows = [r for r in lp_rows if r.get("reliable", True) is not False] or lp_rows
            reliable_rows.sort(key=_lp_liq_score, reverse=True)
            out["lp_top"] = [
                {
                    "corp_name": str(r.get("corp_name") or r.get("corpName") or ""),
                    "typeId": int(r.get("type_id") or r.get("typeId") or 0),
                    "name": str(r.get("name") or r.get("item_name") or r.get("itemName") or ""),
                    "isk_per_lp": r.get("isk_per_lp") if "isk_per_lp" in r else r.get("iskPerLp"),
                    "daily_isk_30d": r.get("daily_isk_30d")
                    if "daily_isk_30d" in r
                    else (r.get("daily_isk") if "daily_isk" in r else r.get("dailyIsk")),
                    "offer_type": str(r.get("offer_type") or ("bpc" if r.get("is_bpc") else "item")),
                }
                for r in reliable_rows[:8]
            ]
    except Exception:
        log.debug("收集 LP 快照失败", exc_info=True)
    return out


def _calc_threshold_dist(price: Any, threshold: Any) -> float | None:
    try:
        if price and threshold and float(price) > 0 and float(threshold) > 0:
            return round((float(threshold) - float(price)) / float(price) * 100.0, 2)
    except (TypeError, ValueError):
        return None
    return None


def collect_watchlist_section() -> list[dict[str, Any]]:
    """收集用户关注列表与阈值距离快照（最多 20 条）。"""
    try:
        from services.market import watchlist_manager

        if not hasattr(watchlist_manager, "get_watchlist"):
            return []
        raw_wl = list(watchlist_manager.get_watchlist() or [])
        items: list[dict[str, Any]] = []
        for w in raw_wl[:20]:
            if not isinstance(w, dict):
                continue
            buy_p = w.get("buy_price")
            sell_p = w.get("sell_price")
            buy_t = w.get("buy_threshold")
            sell_t = w.get("sell_threshold")
            items.append(
                {
                    "typeId": int(w.get("type_id") or w.get("typeId") or 0),
                    "name": str(w.get("zh_name") or w.get("name") or w.get("item_name") or w.get("en_name") or ""),
                    "buy_price": buy_p,
                    "sell_price": sell_p,
                    "added_price": w.get("added_price"),
                    "buy_threshold": buy_t,
                    "sell_threshold": sell_t,
                    "dist_to_buy_pct": _calc_threshold_dist(buy_p, buy_t),
                    "dist_to_sell_pct": _calc_threshold_dist(sell_p, sell_t),
                    "note": str(w.get("note") or ""),
                }
            )
        return items
    except Exception:
        log.debug("收集关注列表快照失败", exc_info=True)
        return []


def collect_inventory_section(region_id: int) -> dict[str, Any]:
    """收集机库持仓 Top15、蓝图摘要与活跃制造计划成本变动。"""
    out: dict[str, Any] = {"holdings_top": [], "blueprint_summary": {}, "plan_cost_impacts": []}
    try:
        hangars = list(inventory_manager.get_hangars() or [])
        aggregated: list[dict[str, Any]] = []
        for hg in hangars:
            if not isinstance(hg, dict):
                continue
            hid = int(hg.get("id") or 0)
            if hid <= 0:
                continue
            hname = str(hg.get("name") or f"机库#{hid}")
            for row in list(inventory_manager.get_inventory_rows(hid, region_id=region_id) or []):
                if not isinstance(row, dict):
                    continue
                qty = int(row.get("quantity") or 0)
                if qty <= 0:
                    continue
                unit_p = float(row.get("unit_price") or 0.0)
                total_v = unit_p * qty
                cost_f: float | None = None
                pnl_pct: float | None = None
                raw_cost = row.get("cost_price")
                try:
                    if raw_cost not in (None, "") and float(raw_cost) > 0:
                        cost_f = float(raw_cost)
                        if unit_p > 0:
                            pnl_pct = round((unit_p - cost_f) / cost_f * 100.0, 2)
                except (TypeError, ValueError):
                    cost_f = None
                aggregated.append(
                    {
                        "typeId": int(row.get("type_id") or 0),
                        "name": str(row.get("name") or ""),
                        "quantity": qty,
                        "unit_price": unit_p if unit_p > 0 else None,
                        "total_value": round(total_v, 2) if total_v > 0 else 0.0,
                        "cost_price": cost_f,
                        "floating_pnl_pct": pnl_pct,
                        "hangar_name": hname,
                    }
                )
        aggregated.sort(key=lambda x: float(x.get("total_value") or 0.0), reverse=True)
        out["holdings_top"] = aggregated[:15]
    except Exception:
        log.debug("收集机库持仓快照失败", exc_info=True)

    try:
        bps = list(inventory_manager.get_blueprints() or [])
        bpo_cnt = sum(1 for b in bps if isinstance(b, dict) and b.get("is_bpo"))
        out["blueprint_summary"] = {"total": len(bps), "bpo": bpo_cnt, "bpc": max(0, len(bps) - bpo_cnt)}
    except Exception:
        log.debug("收集蓝图摘要快照失败", exc_info=True)

    try:
        from services.market import market_chain_service

        if hasattr(market_chain_service, "get_plan_cost_impacts"):
            raw_impacts = list(market_chain_service.get_plan_cost_impacts(region_id=region_id) or [])
            out["plan_cost_impacts"] = [
                {
                    "plan_name": str(p.get("plan_name") or p.get("product_name") or p.get("name") or ""),
                    "product_type_id": int(p.get("product_type_id") or p.get("productTypeId") or 0),
                    "runs": p.get("runs"),
                    "bom_delta_isk": p.get("bom_delta_isk"),
                    "bom_delta_pct": p.get("bom_delta_pct"),
                    "net_impact_isk": p.get("net_impact_isk"),
                    "top_driver_name": str(p.get("top_driver_name") or ""),
                    "top_driver_chg": p.get("top_driver_chg_7d")
                    if "top_driver_chg_7d" in p
                    else p.get("top_driver_chg_pct"),
                }
                for p in raw_impacts[:10]
                if isinstance(p, dict)
            ]
    except Exception:
        log.debug("收集活跃制造计划成本变动失败", exc_info=True)
    return out


def collect_alerts_section(region_id: int) -> list[dict[str, Any]]:
    """收集受影响制造计划预警列表（最多 8 条）。"""
    try:
        from services.market import market_chain_service

        if not hasattr(market_chain_service, "get_affected_plan_alerts"):
            return []
        raw_alerts = list(market_chain_service.get_affected_plan_alerts(region_id=region_id) or [])
        return [
            {
                "typeId": int(a.get("typeId") or a.get("type_id") or 0),
                "name": str(a.get("name") or ""),
                "source": str(a.get("source") or a.get("plan_name") or ""),
                "chg_pct": a.get("chg_pct") if "chg_pct" in a else a.get("chg"),
                "impact_isk": a.get("impact_isk") if "impact_isk" in a else a.get("impact"),
            }
            for a in raw_alerts[:8]
            if isinstance(a, dict)
        ]
    except Exception:
        log.debug("收集预警快照失败", exc_info=True)
        return []


def _register_candidate(
    candidates_map: dict[int, dict[str, Any]],
    tid: int,
    name: str,
    *,
    sell_price: float | None = None,
    buy_price: float | None = None,
    chg_7d: float | None = None,
    daily_isk_30d: float | None = None,
    margin_pct: float | None = None,
    buy_threshold: float | None = None,
    sell_threshold: float | None = None,
) -> None:
    if tid <= 0:
        return
    if tid not in candidates_map:
        if len(candidates_map) >= 18:
            return
        candidates_map[tid] = {
            "typeId": tid,
            "name": str(name or tid),
            "sell_price": None,
            "buy_price": None,
            "spread_pct": None,
            "chg_7d": None,
            "daily_isk_30d": None,
            "margin_pct": None,
            "has_blueprint": False,
        }
    entry = candidates_map[tid]
    if name and not entry["name"]:
        entry["name"] = str(name)
    if sell_price is not None and float(sell_price) > 0 and entry["sell_price"] is None:
        entry["sell_price"] = round(float(sell_price), 2)
    if buy_price is not None and float(buy_price) > 0 and entry["buy_price"] is None:
        entry["buy_price"] = round(float(buy_price), 2)
    for field, val in (("chg_7d", chg_7d), ("daily_isk_30d", daily_isk_30d), ("margin_pct", margin_pct)):
        if val is not None and entry[field] is None:
            try:
                entry[field] = round(float(val), 2)
            except (TypeError, ValueError):
                pass
    if buy_threshold is not None and float(buy_threshold) > 0:
        entry["_buy_threshold"] = float(buy_threshold)
    if sell_threshold is not None and float(sell_threshold) > 0:
        entry["_sell_threshold"] = float(sell_threshold)


def build_candidates_pool(snap: dict[str, Any], region_id: int) -> list[dict[str, Any]]:
    """从快照各板块构建确定性候选标的池（最多 18 个）并补齐报价与蓝图标志。"""
    candidates_map: dict[int, dict[str, Any]] = {}
    for c in snap.get("chains") or []:
        if not isinstance(c, dict):
            continue
        sp7 = c.get("spread_7d")
        for m in c.get("top_movers") or []:
            if isinstance(m, dict):
                _register_candidate(
                    candidates_map,
                    int(m.get("typeId") or 0),
                    str(m.get("name") or ""),
                    chg_7d=m.get("chg_7d"),
                    daily_isk_30d=m.get("daily_isk"),
                    margin_pct=sp7 if isinstance(sp7, (int, float)) else None,
                )
    for w in snap.get("watchlist") or []:
        if isinstance(w, dict):
            _register_candidate(
                candidates_map,
                int(w.get("typeId") or 0),
                str(w.get("name") or ""),
                sell_price=w.get("sell_price"),
                buy_price=w.get("buy_price"),
                buy_threshold=w.get("buy_threshold"),
                sell_threshold=w.get("sell_threshold"),
            )
    for h in snap.get("holdings_top") or []:
        if isinstance(h, dict):
            _register_candidate(
                candidates_map,
                int(h.get("typeId") or 0),
                str(h.get("name") or ""),
                sell_price=h.get("unit_price"),
                margin_pct=h.get("floating_pnl_pct"),
            )
    for lp in snap.get("lp_top") or []:
        if isinstance(lp, dict):
            _register_candidate(
                candidates_map,
                int(lp.get("typeId") or 0),
                str(lp.get("name") or ""),
                daily_isk_30d=lp.get("daily_isk_30d"),
            )

    cand_tids = list(candidates_map.keys())
    if not cand_tids:
        return []
    missing_price_tids = [t for t, e in candidates_map.items() if e["sell_price"] is None or e["buy_price"] is None]
    if missing_price_tids:
        price_map = ai_brief_repo.fetch_latest_market_prices(region_id, missing_price_tids)
        for tid_r, (sell_v, buy_v) in price_map.items():
            e = candidates_map.get(tid_r)
            if not e:
                continue
            if e["sell_price"] is None and sell_v is not None:
                e["sell_price"] = sell_v
            if e["buy_price"] is None and buy_v is not None:
                e["buy_price"] = buy_v
    try:
        from services.industry import bom_cost_engine
        from services.infra.database_manager import get_db

        with get_db().connect("bp", "ref") as conn:
            bp_map = bom_cost_engine.batch_load_blueprint_products(conn, cand_tids)
            for tid_k, entry in candidates_map.items():
                if tid_k in bp_map:
                    entry["has_blueprint"] = True
    except Exception:
        log.debug("批量检查候选标的蓝图失败", exc_info=True)
    for entry in candidates_map.values():
        sp = entry.get("sell_price")
        bp = entry.get("buy_price")
        if isinstance(sp, (int, float)) and isinstance(bp, (int, float)) and sp > 0 and bp > 0:
            entry["spread_pct"] = round((sp - bp) / sp * 100.0, 2)
    return list(candidates_map.values())
