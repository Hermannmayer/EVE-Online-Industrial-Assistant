"""估价域 API：批量文本解析估价、重估价与批量入库。"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException

from core.logger import log
from services import inventory_manager, item_valuation_service
from services.database_manager import get_db

router = APIRouter()

_LINE_RE = re.compile(r"^(?P<name>.+?)(?:\s+|\t+|x)(?P<qty>\d[\d,]*)$", re.IGNORECASE)


def _parse_lines(text: str) -> list[tuple[str, int]]:
    items: list[tuple[str, int]] = []
    for raw in text.splitlines():
        line = raw.strip().replace("*", "")
        if not line:
            continue
        m = _LINE_RE.match(line)
        if m:
            name = m.group("name").strip()
            qty = max(1, int(m.group("qty").replace(",", "")))
        else:
            parts = line.split("\t")
            name = parts[0].strip()
            qty = 1
            if len(parts) > 1 and parts[1].strip().replace(",", "").isdigit():
                qty = max(1, int(parts[1].strip().replace(",", "")))
        if name:
            items.append((name, qty))
    return items


@router.post("/parse")
def parse_and_estimate(payload: dict[str, Any]) -> dict[str, Any]:
    """解析剪贴板物品清单并按指定贸易中心与折扣返回估值明细与合计。"""
    text = str(payload.get("text") or "")
    region = str(payload.get("region") or "Jita")
    discount = float(payload.get("discount", 1.0) or 1.0)
    parsed = _parse_lines(text)
    if not parsed:
        return {"items": [], "unmatched": [], "totals": {"volume": 0, "sell": 0, "buy": 0, "avg": 0}}

    db = get_db()
    resolved: list[tuple[dict[str, Any], int, str]] = []
    unmatched: list[str] = []
    for name, qty in parsed:
        row = db.query_one(
            "ref",
            "SELECT type_id, zh_name, en_name, volume FROM item WHERE zh_name = ? OR en_name = ? LIMIT 1",
            (name, name),
        )
        if not row:
            unmatched.append(name)
            continue
        resolved.append((dict(row), qty, name))

    tids = list({int(r["type_id"]) for r, _, _ in resolved})
    snap_map: dict[int, dict[str, Any]] = {}
    if tids:
        try:
            snap_map = item_valuation_service.get_price_snapshot(tids, hub=region)
        except Exception:
            log.warning("估价获取市场价格快照失败", exc_info=True)
            snap_map = {}

    matched: list[dict[str, Any]] = []
    for row, qty, raw_name in resolved:
        tid = int(row["type_id"])
        snap = snap_map.get(tid, {})
        sell_raw = float(snap.get("sell_price") or 0.0)
        buy_raw = float(snap.get("buy_price") or 0.0)
        avg_raw = (sell_raw + buy_raw) / 2.0 if (sell_raw > 0 and buy_raw > 0) else (sell_raw or buy_raw)
        sell_unit = sell_raw * discount
        buy_unit = buy_raw * discount
        avg_unit = avg_raw * discount
        vol_unit = float(row.get("volume") or 0.0)
        matched.append(
            {
                "type_id": tid,
                "name": row.get("zh_name") or row.get("en_name") or raw_name,
                "en_name": row.get("en_name") or "",
                "qty": qty,
                "volume": round(vol_unit * qty, 2),
                "sell_unit": sell_unit,
                "buy_unit": buy_unit,
                "avg_unit": avg_unit,
                "sell_total": sell_unit * qty,
                "buy_total": buy_unit * qty,
                "avg_total": avg_unit * qty,
            }
        )

    return {
        "region": region,
        "discount": discount,
        "items": matched,
        "unmatched": unmatched,
        "totals": {
            "volume": round(sum(r["volume"] for r in matched), 2),
            "sell": sum(r["sell_total"] for r in matched),
            "buy": sum(r["buy_total"] for r in matched),
            "avg": sum(r["avg_total"] for r in matched),
        },
    }


@router.post("/add-to-hangar")
def add_estimate_to_hangar(payload: dict[str, Any]) -> dict[str, Any]:
    """将估价结果批量写入指定机库 inventory_items（按加权平均成本合并）。"""
    inventory_manager.init_db()
    try:
        hangar_id = int(payload["hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id") from exc

    price_basis = str(payload.get("price_basis") or "sell").lower()
    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise HTTPException(status_code=400, detail="items 不能为空")

    added = 0
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        tid = int(entry.get("type_id") or 0)
        qty = int(entry.get("qty", entry.get("quantity", 0)) or 0)
        if tid <= 0 or qty <= 0:
            continue
        if "cost_price" in entry and entry["cost_price"] is not None:
            cost = float(entry["cost_price"])
        elif price_basis == "buy":
            cost = float(entry.get("buy_unit") or 0.0)
        elif price_basis == "avg":
            cost = float(entry.get("avg_unit") or 0.0)
        else:
            cost = float(entry.get("sell_unit") or 0.0)
        item_id = inventory_manager.add_item(hangar_id, tid, qty, max(0.0, cost))
        if item_id > 0:
            added += 1

    return {"ok": True, "hangar_id": hangar_id, "added": added}
