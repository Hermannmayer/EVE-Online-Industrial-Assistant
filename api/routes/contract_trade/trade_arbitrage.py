"""贸易市场分类树与跨贸易中心套利排行 API。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from core.constants import TRADE_HUB_IDS
from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.market import market_browser_service
from services.market.price_history import get_history_summary

from .._i18n_text import is_english
from .._i18n_text import text as t
from .schemas import _icon_url, _resolve_hub_region_id, _validate_side

router = APIRouter()


_HUB_BY_RID = {int(v): k for k, v in TRADE_HUB_IDS.items()}


_TRADE_SORT_STR_KEYS = frozenset({"z", "e", "name", "en_name"})


_TRADE_SORT_KEYS = frozenset(
    {
        "pm3",
        "spread",
        "pa",
        "pb",
        "src_price",
        "dst_price",
        "v",
        "volume",
        "chg",
        "vola",
        "volb",
        "va",
        "vb",
        "margin_pct",
        "z",
        "e",
    }
)


_SORT_NONE = float("-inf")


def _market_tree_nodes() -> list[dict]:
    """市场分类树节点：zh-CN 沿用中文树，en-US 取 en_name（缺失回退中文）。"""
    if not is_english():
        return market_browser_service.fetch_market_tree()
    rows = get_db().query_all(
        "ref",
        "SELECT market_group_id, parent_group_id, en_name, zh_name FROM market_tree "
        "ORDER BY COALESCE(NULLIF(en_name, ''), zh_name)",
    )
    return [
        {
            "id": int(r["market_group_id"]),
            "p": r["parent_group_id"],
            "n": r["en_name"] or r["zh_name"] or f"G{int(r['market_group_id'])}",
        }
        for r in rows
    ]


def _category_column() -> str:
    """物品分组列：en-US 用 en_group_name，zh-CN 用 zh_group_name。"""
    return "en_group_name" if is_english() else "zh_group_name"


@router.get("/trade/market-tree")
def get_trade_market_tree() -> dict[str, Any]:
    """返回完整市场分类树节点与顶层分类下拉选项（同源于 `reference.db.market_tree`）。"""
    nodes = _market_tree_nodes()
    items = [
        {
            "id": int(n["id"]),
            "parent_id": int(n["p"]) if n.get("p") is not None else None,
            "name": str(n.get("n") or n["id"]),
        }
        for n in nodes
    ]
    categories = [{"id": 0, "name": t("全部品类", "All categories")}] + [
        {"id": it["id"], "name": it["name"]} for it in items if it["parent_id"] is None
    ]
    return {"items": items, "categories": categories}


def _parse_group_ids(group_id: int | None, group_ids: str) -> list[int] | None:
    parsed: list[int] = []
    if group_id is not None and group_id > 0:
        parsed.append(int(group_id))
    for part in group_ids.split(","):
        text = part.strip()
        if text.isdigit() and int(text) > 0:
            parsed.append(int(text))
    return sorted(set(parsed)) if parsed else None


@router.get("/trade/rank")
def trade_rank(
    src_region: str = "Jita",
    dst_region: str = "Amarr",
    from_side: str = "sell",
    to_side: str = "buy",
    group_id: int | None = None,
    group_ids: str = "",
    min_profit: float = 0.0,
    min_margin: float = 0.0,
    hide_unprofitable: bool = True,
    min_liquidity: int = Query(default=1, ge=0),
    change_days: int = Query(default=7, ge=1, le=90),
    category: str = "",
    q: str = "",
    sort_by: str = "pm3",
    sort_desc: bool = True,
    limit: int = Query(default=500, ge=1, le=20000),
) -> dict[str, Any]:
    """跨贸易中心全品类套利价差排行（复用 `fetch_cross_region_spread` + 挂单变化 + 7 日成交量）。"""
    side_a = _validate_side(from_side, "from_side")
    side_b = _validate_side(to_side, "to_side")
    src_id = _resolve_hub_region_id(src_region)
    dst_id = _resolve_hub_region_id(dst_region)
    resolved_group_ids = _parse_group_ids(group_id, group_ids)

    raw_rows = market_browser_service.fetch_cross_region_spread(
        src_id,
        dst_id,
        side_a=side_a,
        side_b=side_b,
        group_ids=resolved_group_ids,
    )
    total_raw = len(raw_rows)

    kw = q.strip().lower()
    cat = category.strip()
    filtered_rows: list[dict[str, Any]] = []
    for r in raw_rows:
        spread = float(r.get("spread") or 0.0)
        pa = float(r.get("pa") or 0.0)
        va = int(r.get("va") or 0)
        vb = int(r.get("vb") or 0)
        if hide_unprofitable and spread <= 0:
            continue
        if min_profit and spread < min_profit:
            continue
        if min_liquidity > 0 and min(va, vb) < min_liquidity:
            continue
        margin_pct = (spread / pa * 100.0) if pa > 0 else 0.0
        if min_margin > 0 and margin_pct < min_margin:
            continue
        if kw:
            zh = str(r.get("z") or "").lower()
            en = str(r.get("e") or "").lower()
            if kw not in zh and kw not in en and kw != str(r["id"]):
                continue
        r["margin_pct"] = margin_pct
        filtered_rows.append(r)

    categories_set: set[str] = set()
    cat_column = _category_column()
    if cat and filtered_rows:
        fids = [int(r["id"]) for r in filtered_rows]
        info_rows = get_db().query_by_ids(
            "ref",
            f"SELECT type_id, {cat_column} AS group_name FROM item WHERE type_id IN ({{placeholders}})",
            fids,
        )
        cat_map = {int(i["type_id"]): str(i["group_name"] or "") for i in info_rows}
        next_rows: list[dict[str, Any]] = []
        for r in filtered_rows:
            grp_name = cat_map.get(int(r["id"]), "")
            if grp_name:
                categories_set.add(grp_name)
            r["category"] = grp_name
            if grp_name == cat:
                next_rows.append(r)
        filtered_rows = next_rows

    if filtered_rows:
        order_change = market_browser_service.fetch_hub_order_change(dst_id, days=change_days)
        row_ids = [int(r["id"]) for r in filtered_rows]
        vol_a_map = get_history_summary(row_ids, region_id=src_id, days=change_days)
        vol_b_map = get_history_summary(row_ids, region_id=dst_id, days=change_days)
        for r in filtered_rows:
            tid = int(r["id"])
            chg_info = order_change.get(tid)
            r["chg"] = chg_info["per_day"] if chg_info else None
            r["chg_days"] = int(chg_info["days"]) if chg_info else 0
            va_info = vol_a_map.get(tid)
            vb_info = vol_b_map.get(tid)
            r["vola"] = va_info["vol"] if va_info else None
            r["volb"] = vb_info["vol"] if vb_info else None

    sort_key = sort_by if sort_by in _TRADE_SORT_KEYS else "pm3"
    en_sort = name_resolver.current_item_language() == "en-US"
    sort_alias = {
        "src_price": "pa",
        "dst_price": "pb",
        "volume": "v",
        "name": "e" if en_sort else "z",
        "en_name": "e",
    }.get(sort_key, sort_key)

    if sort_alias in _TRADE_SORT_STR_KEYS:
        filtered_rows.sort(key=lambda r: str(r.get(sort_alias) or ""), reverse=sort_desc)
    else:
        valid_rows = [r for r in filtered_rows if isinstance(r.get(sort_alias), int | float)]
        missing_rows = [r for r in filtered_rows if not isinstance(r.get(sort_alias), int | float)]
        valid_rows.sort(key=lambda r: float(r[sort_alias]), reverse=sort_desc)
        filtered_rows = valid_rows + missing_rows

    total_filtered = len(filtered_rows)
    selected_rows = filtered_rows[:limit]

    if not cat and selected_rows:
        sids = [int(r["id"]) for r in selected_rows]
        info_rows = get_db().query_by_ids(
            "ref",
            f"SELECT type_id, {cat_column} AS group_name FROM item WHERE type_id IN ({{placeholders}})",
            sids,
        )
        cat_map = {int(i["type_id"]): str(i["group_name"] or "") for i in info_rows}
        for r in selected_rows:
            grp_name = cat_map.get(int(r["id"]), "")
            if grp_name:
                categories_set.add(grp_name)
            r["category"] = grp_name

    out: list[dict[str, Any]] = []
    for r in selected_rows:
        tid = int(r["id"])
        zh = str(r.get("z") or "")
        en = str(r.get("e") or "")
        pa = float(r.get("pa") or 0.0)
        pb = float(r.get("pb") or 0.0)
        spread = float(r.get("spread") or 0.0)
        vol = float(r.get("v") or 0.0)
        pm3 = r.get("pm3")
        out.append(
            {
                "id": tid,
                "type_id": tid,
                "icon_url": _icon_url(tid),
                "z": zh,
                "e": en,
                "name": name_resolver.pick_item_name(zh, en) or str(tid),
                "en_name": en,
                "category": str(r.get("category") or ""),
                "pa": pa,
                "pb": pb,
                "src_price": pa,
                "dst_price": pb,
                "spread": spread,
                "margin_pct": round(float(r.get("margin_pct") or 0.0), 2),
                "v": vol,
                "volume": vol,
                "pm3": float(pm3) if isinstance(pm3, int | float) else None,
                "chg": float(r["chg"]) if isinstance(r.get("chg"), int | float) else None,
                "chg_days": int(r.get("chg_days") or 0),
                "vola": float(r["vola"]) if isinstance(r.get("vola"), int | float) else None,
                "volb": float(r["volb"]) if isinstance(r.get("volb"), int | float) else None,
                "va": int(r.get("va") or 0),
                "vb": int(r.get("vb") or 0),
            }
        )

    raw_fetch_times = market_browser_service.fetch_hub_fetch_time([src_id, dst_id])
    fetch_times = {_HUB_BY_RID.get(rid, str(rid)): ts for rid, ts in raw_fetch_times.items()}

    return {
        "src_region": src_region,
        "dst_region": dst_region,
        "src_region_id": src_id,
        "dst_region_id": dst_id,
        "from_side": side_a,
        "to_side": side_b,
        "hide_unprofitable": hide_unprofitable,
        "min_liquidity": min_liquidity,
        "change_days": change_days,
        "sort_by": sort_alias,
        "sort_desc": sort_desc,
        "total_raw": total_raw,
        "total_filtered": total_filtered,
        "items": out,
        "categories": sorted(categories_set),
        "fetch_times": fetch_times,
    }
