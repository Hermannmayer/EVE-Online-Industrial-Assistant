"""LP 商店兑换排行与 BPC 缺口路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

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
    favorite_corps: str = Query(default=""),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
    solar_system_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """LP 商店兑换排行：复用 `getlpstore.get_lp_exchange_rates`，含税费、BPC BOM 成本与 12 列完整指标。"""
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(accounting_level, broker_level)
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
            solar_system_id=solar_system_id,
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
        if fav_only and fav_set and str(r.get("corp_name") or "").strip() not in fav_set:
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
        "items": filtered[: int(limit)],
        "total": len(filtered),
        "factions": list(res.get("factions") or []),
        "corps": list(res.get("corps") or []),
        "hint": None,
    }


@router.get("/lp/{offer_id}/bpc-gaps")
def pulse_lp_bpc_gaps(
    offer_id: int,
    hangar_id: int | None = Query(default=None),
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    runs: int = Query(default=1, ge=1, le=1000),
    me: float = Query(default=0.0, ge=0.0, le=10.0),
) -> dict[str, Any]:
    """返回 LP BPC 兑品的缺口原料拆解（复用 `bom_cost_engine.get_bpc_material_gaps`）。"""
    bpc_type_id = int(offer_id)
    if _table_exists("mkt", "lp_store_offers"):
        try:
            row = get_db().query_one(
                "mkt",
                "SELECT type_id FROM lp_store_offers WHERE offer_id = ? LIMIT 1",
                (int(offer_id),),
            )
            if row and row["type_id"]:
                bpc_type_id = int(row["type_id"])
        except Exception:
            log.debug("从 lp_store_offers 反查 offer_id=%s 的 type_id 失败", offer_id, exc_info=True)

    try:
        from services.industry.bom_cost_engine import get_bpc_material_gaps

        gaps = get_bpc_material_gaps(
            bpc_type_id,
            hangar_id=hangar_id,
            region_id=int(region_id),
            runs=int(runs),
            me=float(me),
        )
    except Exception as exc:
        log.warning("调用 get_bpc_material_gaps 失败 offer_id=%s bpc_type_id=%s", offer_id, bpc_type_id, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=text("计算 BPC 缺口失败，请稍后重试", "Failed to compute BPC gaps; please try again"),
        ) from exc

    gaps["offer_id"] = int(offer_id)
    gaps["multibuy_text"] = _strip_multibuy_text(str(gaps.get("multibuy_text") or ""))
    return gaps
