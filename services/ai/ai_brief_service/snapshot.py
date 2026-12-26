"""AI 简报本地市场快照采集与 60 秒 TTL 缓存。"""

from __future__ import annotations

import threading
import time
from typing import Any

from core.logger import log
from services.ai import ai_brief_repo
from services.storage import inventory_manager

_BRIEF_SNAPSHOT_CACHE: dict[tuple[str, int, int], tuple[float, dict[str, Any]]] = {}


_BRIEF_SNAPSHOT_LOCK = threading.Lock()


_BRIEF_SNAPSHOT_TTL_SEC = 60.0


def _collect_market_brief_snapshot(scope: str = "all") -> dict[str, Any]:
    """收集用于 AI 投资研判的有界只读本地快照（按 scope 差异化注入，绝不联网，60s TTL 缓存）。"""
    import copy
    import math

    from core.constants import TRADE_HUB_IDS

    sc = str(scope or "market").strip().lower() or "market"
    region_id = int(TRADE_HUB_IDS.get("Jita", 10000002))
    cache_gen = 0
    try:
        from services.esi import data_sync_service

        if hasattr(data_sync_service, "get_cache_generation"):
            cache_gen = int(data_sync_service.get_cache_generation() or 0)
    except Exception:
        cache_gen = 0

    cache_key = (sc, region_id, cache_gen)
    now_mono = time.monotonic()
    with _BRIEF_SNAPSHOT_LOCK:
        cached_entry = _BRIEF_SNAPSHOT_CACHE.get(cache_key)
        if cached_entry is not None and (now_mono - cached_entry[0]) < _BRIEF_SNAPSHOT_TTL_SEC:
            return copy.deepcopy(cached_entry[1])

    snap: dict[str, Any] = {
        "scope": sc,
        "region_id": region_id,
    }
    include_market = sc in ("market", "all")
    include_watchlist = sc in ("watchlist", "all")
    include_inventory = sc in ("inventory", "all")

    if include_market:
        snap["chains"] = []
        snap["barometer"] = {}
        snap["lp_top"] = []
        try:
            from services.market import market_chain_service

            if hasattr(market_chain_service, "get_dynamic_chains"):
                raw_chains = list(market_chain_service.get_dynamic_chains(region_id=region_id) or [])
                snap["chains"] = [
                    {
                        "key": str(c.get("key") or ""),
                        "name": str(c.get("name") or c.get("label") or ""),
                        "spread_7d": c.get("spread_7d") if "spread_7d" in c else c.get("spread7d"),
                        "spread_30d": c.get("spread_30d") if "spread_30d" in c else c.get("spread30d"),
                        "daily_isk_turnover": c.get("daily_isk_turnover")
                        if "daily_isk_turnover" in c
                        else c.get("turnover"),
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
            if hasattr(market_chain_service, "get_economic_barometer"):
                raw_baro = dict(market_chain_service.get_economic_barometer(region_id=region_id, days=180) or {})
                sp_table_raw = list(raw_baro.get("sp_cost_table") or raw_baro.get("spCostTable") or [])
                snap["barometer"] = {
                    "plex_price": raw_baro.get("plex_price") or raw_baro.get("plexPrice"),
                    "plex_chg_7d": raw_baro.get("plex_chg_7d")
                    if "plex_chg_7d" in raw_baro
                    else raw_baro.get("plex_chg7"),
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
                # 仅保留可靠报价（若字段存在）并按流动性加权排序
                reliable_rows = [r for r in lp_rows if r.get("reliable", True) is not False]
                if not reliable_rows:
                    reliable_rows = lp_rows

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

                reliable_rows.sort(key=_lp_liq_score, reverse=True)
                snap["lp_top"] = [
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

    if include_watchlist:
        snap["watchlist"] = []
        try:
            from services.market import watchlist_manager

            if hasattr(watchlist_manager, "get_watchlist"):
                raw_wl = list(watchlist_manager.get_watchlist() or [])
                wl_items: list[dict[str, Any]] = []
                for w in raw_wl[:20]:
                    if not isinstance(w, dict):
                        continue
                    buy_p = w.get("buy_price")
                    sell_p = w.get("sell_price")
                    buy_t = w.get("buy_threshold")
                    sell_t = w.get("sell_threshold")
                    dist_buy_pct: float | None = None
                    dist_sell_pct: float | None = None
                    try:
                        if buy_p and buy_t and float(buy_p) > 0 and float(buy_t) > 0:
                            dist_buy_pct = round((float(buy_t) - float(buy_p)) / float(buy_p) * 100.0, 2)
                    except (TypeError, ValueError):
                        pass
                    try:
                        if sell_p and sell_t and float(sell_p) > 0 and float(sell_t) > 0:
                            dist_sell_pct = round((float(sell_t) - float(sell_p)) / float(sell_p) * 100.0, 2)
                    except (TypeError, ValueError):
                        pass
                    wl_items.append(
                        {
                            "typeId": int(w.get("type_id") or w.get("typeId") or 0),
                            "name": str(
                                w.get("zh_name") or w.get("name") or w.get("item_name") or w.get("en_name") or ""
                            ),
                            "buy_price": buy_p,
                            "sell_price": sell_p,
                            "added_price": w.get("added_price"),
                            "buy_threshold": buy_t,
                            "sell_threshold": sell_t,
                            "dist_to_buy_pct": dist_buy_pct,
                            "dist_to_sell_pct": dist_sell_pct,
                            "note": str(w.get("note") or ""),
                        }
                    )
                snap["watchlist"] = wl_items
        except Exception:
            log.debug("收集关注列表快照失败", exc_info=True)

    if include_inventory:
        snap["holdings_top"] = []
        snap["blueprint_summary"] = {}
        snap["plan_cost_impacts"] = []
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
                    unit_p = float(row.get("unit_price") or 0.0)
                    total_v = unit_p * qty
                    if qty <= 0:
                        continue
                    raw_cost = row.get("cost_price")
                    cost_f: float | None = None
                    pnl_pct: float | None = None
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
            snap["holdings_top"] = aggregated[:15]
        except Exception:
            log.debug("收集机库持仓快照失败", exc_info=True)

        try:
            bps = list(inventory_manager.get_blueprints() or [])
            bpo_cnt = sum(1 for b in bps if isinstance(b, dict) and b.get("is_bpo"))
            snap["blueprint_summary"] = {
                "total": len(bps),
                "bpo": bpo_cnt,
                "bpc": max(0, len(bps) - bpo_cnt),
            }
        except Exception:
            log.debug("收集蓝图摘要快照失败", exc_info=True)

        try:
            from services.market import market_chain_service

            if hasattr(market_chain_service, "get_plan_cost_impacts"):
                raw_impacts = list(market_chain_service.get_plan_cost_impacts(region_id=region_id) or [])
                snap["plan_cost_impacts"] = [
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

    # 预警在 inventory / watchlist / all 中均有用；market 仅做宏观/LP/脑浆，不塞干扰
    if include_inventory or include_watchlist:
        snap["alerts"] = []
        try:
            from services.market import market_chain_service

            if hasattr(market_chain_service, "get_affected_plan_alerts"):
                raw_alerts = list(market_chain_service.get_affected_plan_alerts(region_id=region_id) or [])
                snap["alerts"] = [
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

    # 构建确定性候选标的池（最多 18 个，供 LLM 严格引用 & 后置校验）
    candidates_map: dict[int, dict[str, Any]] = {}

    def _register_candidate(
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
        if chg_7d is not None and entry["chg_7d"] is None:
            try:
                entry["chg_7d"] = round(float(chg_7d), 2)
            except (TypeError, ValueError):
                pass
        if daily_isk_30d is not None and entry["daily_isk_30d"] is None:
            try:
                entry["daily_isk_30d"] = round(float(daily_isk_30d), 2)
            except (TypeError, ValueError):
                pass
        if margin_pct is not None and entry["margin_pct"] is None:
            try:
                entry["margin_pct"] = round(float(margin_pct), 2)
            except (TypeError, ValueError):
                pass
        if buy_threshold is not None and float(buy_threshold) > 0:
            entry["_buy_threshold"] = float(buy_threshold)
        if sell_threshold is not None and float(sell_threshold) > 0:
            entry["_sell_threshold"] = float(sell_threshold)

    for c in snap.get("chains") or []:
        if not isinstance(c, dict):
            continue
        sp7 = c.get("spread_7d")
        for m in c.get("top_movers") or []:
            if isinstance(m, dict):
                _register_candidate(
                    int(m.get("typeId") or 0),
                    str(m.get("name") or ""),
                    chg_7d=m.get("chg_7d"),
                    daily_isk_30d=m.get("daily_isk"),
                    margin_pct=sp7 if isinstance(sp7, (int, float)) else None,
                )

    for w in snap.get("watchlist") or []:
        if isinstance(w, dict):
            _register_candidate(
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
                int(h.get("typeId") or 0),
                str(h.get("name") or ""),
                sell_price=h.get("unit_price"),
                margin_pct=h.get("floating_pnl_pct"),
            )

    for lp in snap.get("lp_top") or []:
        if isinstance(lp, dict):
            _register_candidate(
                int(lp.get("typeId") or 0),
                str(lp.get("name") or ""),
                daily_isk_30d=lp.get("daily_isk_30d"),
            )

    cand_tids = list(candidates_map.keys())
    if cand_tids:
        # 补齐最新 sell_price / buy_price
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

        # 批量检查是否有制造蓝图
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

    snap["candidates"] = list(candidates_map.values())
    with _BRIEF_SNAPSHOT_LOCK:
        expired = [k for k, (ts, _) in _BRIEF_SNAPSHOT_CACHE.items() if (now_mono - ts) >= _BRIEF_SNAPSHOT_TTL_SEC]
        for k in expired:
            _BRIEF_SNAPSHOT_CACHE.pop(k, None)
        _BRIEF_SNAPSHOT_CACHE[cache_key] = (now_mono, copy.deepcopy(snap))
    return snap
