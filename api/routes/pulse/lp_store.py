"""LP 商店兑换排行与 BPC 缺口路由。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from core.logger import log
from services.infra.database_manager import get_db

from .._i18n_text import text
from .schemas import (
    _DEFAULT_REGION_ID,
    _calc_tax_rates,
    _strip_multibuy_text,
    _table_exists,
)

router = APIRouter()


class NpcStationItem(BaseModel):
    station_id: int
    station_name: str
    solar_system_id: int
    solar_system_name: str
    security: float
    security_band: str
    region_id: int
    region_name: str
    corp_id: int
    corp_name: str
    highsec_jumps: int | None = None
    shortest_jumps: int | None = None


class LpCorpStationsResponse(BaseModel):
    corp_id: int
    corp_name: str
    en_corp_name: str
    origin_system_id: int
    origin_system_name: str
    total_stations: int
    highsec_stations: int
    stations: list[NpcStationItem]


def _resolve_lp_hangar_params(
    hangar_id: int | None,
    solar_system_id: int | None,
) -> tuple[int | None, float, float, float, str]:
    """根据用户选定机库解析 (solar_system_id, facility_tax_rate, structure_cost_mult, structure_mat_mult, label)。"""
    from services.industry.hangar_industry_config import STRUCTURE_BASE
    from services.storage import inventory_manager

    eff_sys = solar_system_id
    fac_tax = 0.01
    cost_mult = 1.0
    mat_mult = 1.0
    fac_label = "default"
    if hangar_id is not None and int(hangar_id) > 0:
        try:
            h_sys = inventory_manager.get_hangar_system_id(int(hangar_id))
            if h_sys:
                eff_sys = int(h_sys)
            cfg = inventory_manager.get_hangar_config(int(hangar_id)) or {}
            ftype = str(cfg.get("facility_type") or "npc").strip().lower()
            base = STRUCTURE_BASE.get(ftype, STRUCTURE_BASE["npc"])
            cost_mult = float(base.get("cost", 1.0))
            mat_mult = float(base.get("mat", 1.0))
            raw_ftax = cfg.get("facility_tax")
            if raw_ftax is not None:
                fac_tax = max(0.0, float(raw_ftax))
            fac_label = ftype
        except Exception:
            log.debug("读取机库工业配置失败 hangar_id=%s", hangar_id, exc_info=True)
    return eff_sys, fac_tax, cost_mult, mat_mult, fac_label


@router.get("/lp")
def pulse_lp(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    limit: int = Query(default=200, ge=10, le=500),
    faction: str = Query(default=""),
    corp_id: int = Query(default=0),
    q: str = Query(default=""),
    price_basis: str = Query(default="sell"),
    offer_type: str = Query(default="all"),
    min_daily_isk: float = Query(default=0.0, ge=0.0),
    min_liquidity: float = Query(default=0.0, ge=0.0),
    min_profit: float = Query(default=-1e18),
    sort_by: str = Query(default="isk_per_lp"),
    fav_only: bool = Query(default=False),
    reliable_only: bool = Query(default=False),
    favorite_corps: str = Query(default=""),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
    solar_system_id: int | None = Query(default=None),
    hangar_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """LP 商店兑换排行：复用 `getlpstore.get_lp_exchange_rates`，含机库安装费、统一税费口径与 BPC BOM 成本。"""
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(accounting_level, broker_level)
    eff_sys, fac_tax, cost_mult, mat_mult, fac_label = _resolve_lp_hangar_params(hangar_id, solar_system_id)
    try:
        from services.importers.getlpstore import get_lp_exchange_rates

        res = get_lp_exchange_rates(
            region_id=int(region_id),
            limit=0,
            min_daily_isk=float(min_daily_isk),
            faction=(faction or "").strip(),
            corp_id=int(corp_id or 0),
            price_mode=(price_basis or "sell").strip().lower(),
            query=(q or "").strip(),
            offer_type=(offer_type or "all").strip().lower(),
            sales_tax_pct=sales_tax_pct,
            broker_fee_pct=broker_fee_pct,
            solar_system_id=eff_sys,
            facility_tax_rate=fac_tax,
            structure_cost_mult=cost_mult,
            structure_mat_mult=mat_mult,
        )
    except Exception:
        log.warning("调用 get_lp_exchange_rates 失败", exc_info=True)
        return {
            "synced": False,
            "updated_at": None,
            "items": [],
            "factions": [],
            "corps": [],
            "total": 0,
            "hint": text(
                "LP 商店数据计算失败，请确认本地数据表已同步。",
                "Failed to compute LP store data; check that the local data tables have been synced.",
            ),
        }

    if not res.get("synced"):
        return {
            "synced": False,
            "updated_at": res.get("updated_at"),
            "items": [],
            "factions": list(res.get("factions") or []),
            "corps": list(res.get("corps") or []),
            "total": 0,
            "hint": text(
                "本地暂无 lp_store_offers 数据，请先在顶部「数据同步」更新 LP 商店。",
                "No local lp_store_offers data yet; update the LP store from Data Sync in the top bar first.",
            ),
        }

    fav_set = {s.strip() for s in (favorite_corps or "").split(",") if s.strip()}
    rows = [dict(r) for r in list(res.get("rows") or []) if isinstance(r, dict)]
    filtered: list[dict[str, Any]] = []
    for r in rows:
        if fav_only and (not fav_set or str(r.get("corp_name") or "").strip() not in fav_set):
            continue
        if reliable_only and r.get("reliable") is False:
            continue
        if float(r.get("net_profit") or 0.0) < min_profit:
            continue
        if float(r.get("liquidity_score") or 0.0) < min_liquidity:
            continue
        tid = int(r.get("type_id") or 0)
        r["icon_url"] = f"/api/icons/{tid}.png" if tid > 0 else ""
        r["is_favorite_corp"] = str(r.get("corp_name") or "").strip() in fav_set
        filtered.append(r)

    sk = (sort_by or "isk_per_lp").strip().lower()
    if sk == "liquidity":
        filtered.sort(
            key=lambda x: (
                -float(x.get("liquidity_score") or 0.0),
                -float(x.get("isk_per_lp") or 0.0),
                int(x.get("offer_id") or 0),
                int(x.get("type_id") or 0),
            )
        )
    elif sk == "daily_isk":
        filtered.sort(
            key=lambda x: (
                -float(x.get("daily_isk_30d") or 0.0),
                -float(x.get("isk_per_lp") or 0.0),
                int(x.get("offer_id") or 0),
                int(x.get("type_id") or 0),
            )
        )
    elif sk == "instant_isk_per_lp":
        filtered.sort(
            key=lambda x: (
                -float(x.get("instant_isk_per_lp") or 0.0),
                -float(x.get("daily_isk_30d") or 0.0),
                int(x.get("offer_id") or 0),
                int(x.get("type_id") or 0),
            )
        )
    else:
        filtered.sort(
            key=lambda x: (
                -float(x.get("isk_per_lp") or 0.0),
                -float(x.get("daily_isk_30d") or 0.0),
                int(x.get("offer_id") or 0),
                int(x.get("type_id") or 0),
            )
        )

    return {
        "synced": True,
        "updated_at": res.get("updated_at"),
        "sales_tax_pct": sales_tax_pct,
        "broker_fee_pct": broker_fee_pct,
        "facility_type": fac_label,
        "items": filtered[: int(limit)],
        "total": len(filtered),
        "factions": list(res.get("factions") or []),
        "corps": list(res.get("corps") or []),
        "hint": None,
    }


@router.get("/lp/{offer_id}/bpc-gaps")
def pulse_lp_bpc_gaps(
    offer_id: int,
    corp_id: int | None = Query(default=None),
    hangar_id: int | None = Query(default=None),
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    runs: int = Query(default=1, ge=1, le=1000),
    me: float = Query(default=0.0, ge=0.0, le=10.0),
) -> dict[str, Any]:
    """返回 LP BPC 兑品的缺口原料拆解与兑换必交 required_items（势力 BPC 固定 ME 0 + 机库建筑减免）。"""
    import json

    bpc_type_id = int(offer_id)
    req_items_raw: list[dict[str, Any]] = []
    if _table_exists("mkt", "lp_store_offers"):
        try:
            if corp_id and int(corp_id) > 0:
                row = get_db().query_one(
                    "mkt",
                    "SELECT type_id, req_items_json FROM lp_store_offers WHERE corp_id = ? AND offer_id = ? LIMIT 1",
                    (int(corp_id), int(offer_id)),
                )
            else:
                row = get_db().query_one(
                    "mkt",
                    "SELECT type_id, req_items_json FROM lp_store_offers WHERE offer_id = ? LIMIT 1",
                    (int(offer_id),),
                )
            if row and row["type_id"]:
                bpc_type_id = int(row["type_id"])
                try:
                    req_items_raw = json.loads(str(row["req_items_json"] or "[]"))
                except (TypeError, ValueError):
                    req_items_raw = []
        except Exception:
            log.debug("从 lp_store_offers 反查 offer_id=%s 的 type_id 失败", offer_id, exc_info=True)

    _sys, _ftax, _cmult, mat_mult, fac_label = _resolve_lp_hangar_params(hangar_id, None)
    try:
        from services.industry.bom_cost_engine import get_bpc_material_gaps

        gaps = get_bpc_material_gaps(
            bpc_type_id,
            hangar_id=hangar_id,
            region_id=int(region_id),
            runs=int(runs),
            me=0.0,
        )
    except Exception as exc:
        log.warning("调用 get_bpc_material_gaps 失败 offer_id=%s bpc_type_id=%s", offer_id, bpc_type_id, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=text("计算 BPC 缺口失败，请稍后重试", "Failed to compute BPC gaps; please try again"),
        ) from exc

    # 合并 LP 兑换所需的 required_items（白板船体/模块/铭牌）
    req_lines: list[dict[str, Any]] = []
    extra_multibuy: list[str] = []
    if req_items_raw:
        from .schemas import _latest_prices_map, _resolve_type_names

        req_tids = [int(x.get("type_id") or 0) for x in req_items_raw if int(x.get("type_id") or 0) > 0]
        req_names = _resolve_type_names(req_tids)
        req_prices = _latest_prices_map(req_tids, int(region_id))
        for x in req_items_raw:
            rtid = int(x.get("type_id") or 0)
            rqty = int(float(x.get("quantity") or 0) * max(1, int(runs)))
            if rtid <= 0 or rqty <= 0:
                continue
            rname = req_names.get(rtid, f"Type #{rtid}")
            rprice = float(req_prices.get(rtid, {}).get("sell_price") or 0.0)
            req_lines.append(
                {
                    "type_id": rtid,
                    "name": rname,
                    "required_qty": rqty,
                    "in_hangar_qty": 0,
                    "missing_qty": rqty,
                    "unit_price": rprice,
                    "missing_cost": round(rprice * rqty, 2),
                    "is_lp_required": True,
                }
            )
            extra_multibuy.append(f"{_strip_multibuy_text(rname)} {rqty}")

    gaps["offer_id"] = int(offer_id)
    gaps["facility_type"] = fac_label
    gaps["structure_mat_mult"] = mat_mult
    gaps["required_items"] = req_lines
    base_mb = _strip_multibuy_text(str(gaps.get("multibuy_text") or ""))
    merged_mb = "\n".join([*extra_multibuy, *([base_mb] if base_mb else [])])
    gaps["multibuy_text"] = merged_mb
    if req_lines:
        gaps["total_missing_cost"] = round(
            float(gaps.get("total_missing_cost") or 0.0) + sum(float(x["missing_cost"]) for x in req_lines),
            2,
        )
    return gaps


@router.get("/lp/corp-stations", response_model=LpCorpStationsResponse)
async def pulse_lp_corp_stations(
    corp_id: int = Query(..., ge=1),
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    origin_system_id: int | None = Query(default=None),
    highsec_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    """查询指定 NPC 军团全宇宙支持 LP 商店兑换的空间站及距市场枢纽的跳数。"""
    from services.importers.npc_store_locations import get_lp_corp_stations

    return await asyncio.to_thread(
        get_lp_corp_stations,
        int(corp_id),
        region_id=int(region_id),
        origin_system_id=origin_system_id,
        highsec_only=bool(highsec_only),
        limit=int(limit),
    )
