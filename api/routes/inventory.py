"""机库库存与蓝图库读写路由。"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.logger import log
from services import inventory_manager, item_valuation_service
from services.database_manager import get_db
from services.event_bus import EVENT_INVENTORY_CHANGED, get_event_bus

router = APIRouter()

_IMPORT_LINE_RE = re.compile(r"^(?P<name>.+?)(?:\s+|\t+|x)(?P<qty>\d[\d,]*)$", re.IGNORECASE)


def _parse_clipboard_lines(text: str) -> list[tuple[str, int]]:
    items: list[tuple[str, int]] = []
    for raw in text.splitlines():
        line = raw.strip().replace("*", "")
        if not line:
            continue
        m = _IMPORT_LINE_RE.match(line)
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


def _ensure_tables() -> None:
    inventory_manager.init_db()


def _attach_item_names(rows: list[dict[str, Any]], id_key: str) -> None:
    if not rows:
        return
    ids = list({int(r[id_key]) for r in rows if r.get(id_key) is not None})
    if not ids:
        return
    db = get_db()
    meta_rows = db.query_by_ids(
        "ref",
        "SELECT type_id, zh_name, en_name, volume FROM item WHERE type_id IN ({placeholders})",
        ids,
    )
    meta = {int(m["type_id"]): dict(m) for m in meta_rows}
    for r in rows:
        tid = int(r.get(id_key) or 0)
        info = meta.get(tid, {})
        r.setdefault("zh_name", info.get("zh_name") or "")
        r.setdefault("en_name", info.get("en_name") or "")
        r.setdefault("name", info.get("zh_name") or info.get("en_name") or str(tid))
        r.setdefault("volume", float(info.get("volume") or 0.0))


@router.get("/items")
def list_inventory_items(
    hangar_id: int | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
) -> dict[str, Any]:
    """查询机库物品库存列表（支持按 hangar_id 过滤，自动关联中英文名）。"""
    _ensure_tables()
    db = get_db()
    if hangar_id is not None:
        rows = [
            dict(r)
            for r in db.query_all(
                "user",
                "SELECT * FROM inventory_items WHERE hangar_id = ? ORDER BY type_id LIMIT ?",
                (hangar_id, limit),
            )
        ]
    else:
        rows = [
            dict(r)
            for r in db.query_all(
                "user",
                "SELECT * FROM inventory_items ORDER BY hangar_id, type_id LIMIT ?",
                (limit,),
            )
        ]
    _attach_item_names(rows, "type_id")
    return {"items": rows, "count": len(rows)}


@router.post("/items")
def upsert_inventory_item(payload: dict[str, Any]) -> dict[str, Any]:
    """新增或更新机库物品数量与成本（mode: add 加权合并 | set 全量覆盖）。"""
    _ensure_tables()
    try:
        hangar_id = int(payload["hangar_id"])
        type_id = int(payload["type_id"])
        quantity = int(payload.get("quantity", 0))
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"参数无效: {exc}") from exc
    cost_price = float(payload.get("cost_price", 0.0) or 0.0)
    mode = str(payload.get("mode") or "add").lower()
    if mode == "set":
        item_id = inventory_manager.set_item_quantity(
            hangar_id, type_id, quantity, cost_price if "cost_price" in payload else None
        )
    else:
        if quantity <= 0:
            raise HTTPException(status_code=400, detail="数量必须大于 0")
        item_id = inventory_manager.add_item(hangar_id, type_id, quantity, cost_price)
    get_event_bus().publish(
        EVENT_INVENTORY_CHANGED,
        {"action": "upsert_item", "hangar_id": hangar_id, "type_id": type_id},
    )
    return {"ok": True, "id": item_id, "hangar_id": hangar_id, "type_id": type_id, "quantity": quantity}


@router.patch("/items/{item_id}")
def patch_inventory_item(item_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """修改指定库存条目的数量、成本价或移动至其他机库。"""
    _ensure_tables()
    db = get_db()
    existing = db.query_one("user", "SELECT * FROM inventory_items WHERE id = ?", (item_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="库存条目不存在")
    updated = False
    if "quantity" in payload and payload["quantity"] is not None:
        qty = int(payload["quantity"])
        if qty < 0:
            raise HTTPException(status_code=400, detail="数量不能为负数")
        updated = inventory_manager.update_quantity(item_id, qty) or updated
    if "cost_price" in payload and payload["cost_price"] is not None:
        cost = float(payload["cost_price"])
        updated = inventory_manager.update_cost_price(item_id, cost) or updated
    if "hangar_id" in payload and payload["hangar_id"] is not None:
        target_hangar = int(payload["hangar_id"])
        if target_hangar != int(existing["hangar_id"]):
            inventory_manager.move_items([item_id], target_hangar)
            updated = True
    row = db.query_one("user", "SELECT * FROM inventory_items WHERE id = ?", (item_id,))
    if updated:
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "patch_item", "item_id": item_id})
    return {"ok": True, "updated": updated, "item": dict(row) if row else None}


@router.delete("/items/{item_id}")
def delete_inventory_item(item_id: int) -> dict[str, Any]:
    """删除单条库存记录。"""
    _ensure_tables()
    ok = inventory_manager.remove_item(item_id)
    if not ok:
        raise HTTPException(status_code=404, detail="库存条目不存在")
    get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "delete_item", "item_id": item_id})
    return {"ok": True, "deleted_id": item_id}


@router.post("/items/batch-cost")
def batch_update_cost_price(payload: dict[str, Any]) -> dict[str, Any]:
    """批量修改库存条目成本价。支持 item_ids+cost_price 或 items:[{id, cost_price}]。"""
    _ensure_tables()
    updated = 0
    if isinstance(payload.get("items"), list):
        for entry in payload["items"]:
            if not isinstance(entry, dict) or entry.get("id") is None:
                continue
            cost = float(entry.get("cost_price", 0.0) or 0.0)
            if inventory_manager.update_cost_price(int(entry["id"]), cost):
                updated += 1
    else:
        raw_ids = payload.get("item_ids") or []
        if not isinstance(raw_ids, list) or not raw_ids:
            raise HTTPException(status_code=400, detail="请提供 item_ids 或 items")
        cost = float(payload.get("cost_price", 0.0) or 0.0)
        for raw_id in raw_ids:
            if inventory_manager.update_cost_price(int(raw_id), cost):
                updated += 1
    if updated > 0:
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "batch_cost", "updated": updated})
    return {"ok": True, "updated": updated}


@router.post("/items/import-preview")
def preview_inventory_import(payload: dict[str, Any]) -> dict[str, Any]:
    """解析剪贴板文本并与目标机库当前库存比对，返回导入预览清单。"""
    _ensure_tables()
    hangar_id = int(payload.get("hangar_id") or 0)
    text = str(payload.get("text") or "")
    mode = str(payload.get("mode") or "add").lower()
    region = str(payload.get("region") or "Jita")

    parsed = _parse_clipboard_lines(text)
    if not parsed:
        return {"items": [], "unmatched": [], "mode": mode, "hangar_id": hangar_id}

    aggregated: dict[str, int] = {}
    for name, qty in parsed:
        aggregated[name] = aggregated.get(name, 0) + qty

    db = get_db()
    resolved: dict[int, dict[str, Any]] = {}
    unmatched: list[str] = []
    for name, qty in aggregated.items():
        row = db.query_one(
            "ref",
            "SELECT type_id, zh_name, en_name FROM item WHERE zh_name = ? OR en_name = ? LIMIT 1",
            (name, name),
        )
        if not row:
            unmatched.append(name)
            continue
        tid = int(row["type_id"])
        entry = resolved.setdefault(
            tid,
            {
                "type_id": tid,
                "name": row["zh_name"] or row["en_name"] or name,
                "en_name": row["en_name"] or "",
                "qty": 0,
            },
        )
        entry["qty"] += qty

    tids = list(resolved.keys())
    existing_map: dict[int, dict[str, Any]] = {}
    if hangar_id and tids:
        for r in db.query_all(
            "user",
            f"SELECT id, type_id, quantity, cost_price FROM inventory_items WHERE hangar_id = ? AND type_id IN ({','.join('?' * len(tids))})",
            (hangar_id, *tids),
        ):
            existing_map[int(r["type_id"])] = dict(r)

    price_map: dict[int, dict[str, Any]] = {}
    if tids:
        try:
            price_map = item_valuation_service.get_price_snapshot(tids, hub=region)
        except Exception:
            log.warning("导入预览读取市场快照失败", exc_info=True)
            price_map = {}

    preview_items: list[dict[str, Any]] = []
    for tid, info in resolved.items():
        old_row = existing_map.get(tid)
        old_qty = int(old_row["quantity"]) if old_row else 0
        old_cost = float(old_row["cost_price"] or 0.0) if old_row else 0.0
        snap = price_map.get(tid, {})
        suggested_cost = old_cost if old_cost > 0 else float(snap.get("sell_price") or 0.0)
        new_qty = info["qty"] if mode == "overwrite" else old_qty + info["qty"]
        action = "new" if not old_row else ("update" if new_qty != old_qty else "same")
        preview_items.append(
            {
                "type_id": tid,
                "name": info["name"],
                "en_name": info["en_name"],
                "import_qty": info["qty"],
                "old_qty": old_qty,
                "new_qty": new_qty,
                "delta": new_qty - old_qty,
                "cost_price": round(suggested_cost, 2),
                "action": action,
                "checked": True,
            }
        )
    return {
        "hangar_id": hangar_id,
        "mode": mode,
        "items": preview_items,
        "unmatched": unmatched,
    }


@router.post("/items/import-apply")
def apply_inventory_import(payload: dict[str, Any]) -> dict[str, Any]:
    """将审查确认后的剪贴板导入项批量落库（overwrite 全量覆盖 | add 增量累加）。"""
    _ensure_tables()
    try:
        hangar_id = int(payload["hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id") from exc
    mode = str(payload.get("mode") or "add").lower()
    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list):
        raise HTTPException(status_code=400, detail="items 必须为数组")

    applied = 0
    for entry in raw_items:
        if not isinstance(entry, dict) or not entry.get("checked", True):
            continue
        tid = int(entry.get("type_id") or 0)
        qty = int(entry.get("import_qty", entry.get("quantity", 0)) or 0)
        cost = float(entry.get("cost_price", 0.0) or 0.0)
        if tid <= 0:
            continue
        if mode == "overwrite":
            inventory_manager.set_item_quantity(hangar_id, tid, max(0, qty), cost if cost >= 0 else None)
            applied += 1
        elif qty > 0:
            inventory_manager.add_item(hangar_id, tid, qty, max(0.0, cost))
            applied += 1
    if applied > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "import_items", "hangar_id": hangar_id, "applied": applied},
        )
    return {"ok": True, "hangar_id": hangar_id, "mode": mode, "applied": applied}


@router.get("/blueprints")
def list_inventory_blueprints(
    hangar_id: int | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
) -> dict[str, Any]:
    """查询蓝图库列表（支持按 hangar_id 过滤，自动补全中英文名与兼容字段）。"""
    _ensure_tables()
    db = get_db()
    if hangar_id is not None:
        rows = [
            dict(r)
            for r in db.query_all(
                "user",
                "SELECT * FROM user_blueprints WHERE hangar_id = ? ORDER BY id DESC LIMIT ?",
                (hangar_id, limit),
            )
        ]
    else:
        rows = [
            dict(r)
            for r in db.query_all(
                "user",
                "SELECT * FROM user_blueprints ORDER BY id DESC LIMIT ?",
                (limit,),
            )
        ]
    _attach_item_names(rows, "blueprint_type_id")
    for r in rows:
        r.setdefault("type_id", r.get("blueprint_type_id"))
        r.setdefault("me", r.get("me_level", 0))
        r.setdefault("te", r.get("te_level", 0))
        r.setdefault("is_copy", not bool(r.get("is_bpo", 1)))
    return {"items": rows, "count": len(rows)}


@router.post("/items/batch-move")
def batch_move_inventory_items(payload: dict[str, Any]) -> dict[str, Any]:
    """批量将选中的库存条目移动到目标机库。"""
    _ensure_tables()
    raw_ids = payload.get("item_ids") or []
    try:
        target_hangar = int(payload["target_hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 target_hangar_id") from exc
    ids = [int(x) for x in raw_ids if x is not None]
    if not ids:
        raise HTTPException(status_code=400, detail="item_ids 不能为空")
    moved = inventory_manager.move_items(ids, target_hangar)
    if moved > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "batch_move", "target_hangar_id": target_hangar, "moved": moved},
        )
    return {"ok": True, "moved": moved, "target_hangar_id": target_hangar}


@router.patch("/blueprints/{bp_id}")
def patch_inventory_blueprint(bp_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """修改蓝图所在机库、ME/TE、流程数或每流程成本。"""
    _ensure_tables()
    db = get_db()
    existing = db.query_one("user", "SELECT * FROM user_blueprints WHERE id = ?", (bp_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="蓝图记录不存在")
    updates: list[str] = []
    params: list[Any] = []
    field_map = {
        "hangar_id": ("hangar_id", int),
        "me_level": ("me_level", int),
        "te_level": ("te_level", int),
        "runs": ("runs", int),
        "cost_per_run": ("cost_per_run", float),
    }
    for key, (col, caster) in field_map.items():
        if key in payload and payload[key] is not None:
            try:
                val = caster(payload[key])
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"字段 {key} 格式无效") from exc
            if key == "me_level":
                val = max(0, min(10, int(val)))
            elif key == "te_level":
                val = max(0, min(20, int(val)))
            elif key == "cost_per_run":
                val = max(0.0, float(val))
            updates.append(f"{col} = ?")
            params.append(val)
    if updates:
        params.append(bp_id)
        db.execute_write("user", f"UPDATE user_blueprints SET {', '.join(updates)} WHERE id = ?", tuple(params))
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "patch_blueprint", "blueprint_id": bp_id})
    row = db.query_one("user", "SELECT * FROM user_blueprints WHERE id = ?", (bp_id,))
    return {"ok": True, "blueprint": dict(row) if row else None}


@router.delete("/blueprints/{bp_id}")
def delete_inventory_blueprint(bp_id: int) -> dict[str, Any]:
    """删除单条蓝图记录。"""
    _ensure_tables()
    ok = inventory_manager.delete_blueprint(bp_id)
    if not ok:
        raise HTTPException(status_code=404, detail="蓝图记录不存在")
    get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "delete_blueprint", "blueprint_id": bp_id})
    return {"ok": True, "deleted_id": bp_id}


@router.get("/hangars")
def list_hangars() -> dict[str, Any]:
    """列出所有已配置机库。"""
    _ensure_tables()
    hangars = inventory_manager.get_hangars()
    return {"items": hangars, "count": len(hangars)}


@router.get("/hangars/{hangar_id}/stock")
def get_hangar_stock(hangar_id: int, limit: int = Query(default=200, ge=1, le=2000)) -> dict[str, Any]:
    """查询指定机库库存（按数量降序截断）。"""
    _ensure_tables()
    stock = inventory_manager.get_hangar_stock(hangar_id)
    pairs = sorted(stock.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    return {
        "hangar_id": hangar_id,
        "total_types": len(stock),
        "items": [{"type_id": int(tid), "quantity": int(qty)} for tid, qty in pairs],
    }


@router.post("/blueprints")
def create_inventory_blueprint(payload: dict[str, Any]) -> dict[str, Any]:
    """新增单条蓝图记录（可用于手动入库或 T2 发明结果结算入库）。"""
    _ensure_tables()
    from services import blueprint_inventory_service as bp_svc

    try:
        hangar_id = int(payload.get("hangar_id") or 1)
        bp_type_id = int(payload["blueprint_type_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请提供有效的 hangar_id 与 blueprint_type_id") from exc

    is_bpo = bool(payload.get("is_bpo", False))
    me_level = max(0, min(10, int(payload.get("me_level", 0) or 0)))
    te_level = max(0, min(20, int(payload.get("te_level", 0) or 0)))
    runs = max(1, int(payload.get("runs", 1) or 1))
    quantity = max(1, int(payload.get("quantity", 1) or 1))
    cost_per_run = max(0.0, float(payload.get("cost_per_run", 0.0) or 0.0))
    notes = str(payload.get("notes", "") or "").strip()

    bp_id = bp_svc.add_blueprint(
        hangar_id=hangar_id,
        blueprint_type_id=bp_type_id,
        is_bpo=is_bpo,
        me_level=me_level,
        te_level=te_level,
        runs=runs,
        quantity=quantity,
        notes=notes,
        cost_per_run=cost_per_run,
    )
    get_event_bus().publish(
        EVENT_INVENTORY_CHANGED,
        {"action": "create_blueprint", "blueprint_id": bp_id, "hangar_id": hangar_id},
    )
    return {"ok": True, "id": bp_id}


@router.post("/blueprints/import-preview")
def preview_blueprint_import(payload: dict[str, Any]) -> dict[str, Any]:
    """解析剪贴板蓝图清单，并与目标机库现有蓝图做增减差异对比。"""
    import re

    _ensure_tables()
    text = str(payload.get("text", "") or "").strip()
    hangar_id = int(payload.get("hangar_id") or 1)
    if not text:
        return {"hangar_id": hangar_id, "items": [], "unmatched": []}

    db = get_db()
    existing_rows = [
        dict(r)
        for r in db.query_all(
            "user",
            "SELECT * FROM user_blueprints WHERE hangar_id = ?",
            (hangar_id,),
        )
    ]
    existing_by_key: dict[tuple[int, int, int, int], dict[str, Any]] = {}
    for er in existing_rows:
        key = (
            int(er.get("blueprint_type_id", 0)),
            int(er.get("is_bpo", 1)),
            int(er.get("me_level", 0)),
            int(er.get("te_level", 0)),
        )
        existing_by_key[key] = er

    items: list[dict[str, Any]] = []
    unmatched: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = [c.strip() for c in line.split("\t") if c.strip()]
        name_cand = parts[0] if parts else line
        qty = 1
        me = 0
        te = 0
        runs = 1
        is_bpo = True

        # 解析拷贝/原图标识
        low = line.lower()
        if "copy" in low or "拷贝" in line or "bpc" in low:
            is_bpo = False

        # 解析 ME / TE / Runs
        m_me = re.search(r"me\s*[:=]?\s*(\d+)", low)
        m_te = re.search(r"te\s*[:=]?\s*(\d+)", low)
        m_runs = re.search(r"(?:runs?|流程)\s*[:=]?\s*(\d+)", low)
        if m_me:
            me = max(0, min(10, int(m_me.group(1))))
        if m_te:
            te = max(0, min(20, int(m_te.group(1))))
        if m_runs:
            runs = max(1, int(m_runs.group(1)))

        if len(parts) >= 2:
            m_q = re.match(r"^([\d,]+)$", parts[1].replace(" ", ""))
            if m_q:
                qty = max(1, int(m_q.group(1).replace(",", "")))
        else:
            m_tail = re.match(r"^(.+?)\s+[xX×]?(\d+)$", name_cand)
            if m_tail:
                name_cand = m_tail.group(1).strip()
                qty = max(1, int(m_tail.group(2)))

        # 去掉末尾括号或 ME/TE 注释再查 reference.item
        clean_name = re.sub(r"\s*(?:\(.*?\)|ME\s*\d+|TE\s*\d+|BPO|BPC).*$", "", name_cand, flags=re.I).strip()
        row = db.query_one(
            "ref",
            "SELECT type_id, zh_name, en_name FROM item WHERE zh_name = ? OR en_name = ? LIMIT 1",
            (clean_name, clean_name),
        )
        if not row and clean_name:
            row = db.query_one(
                "ref",
                "SELECT type_id, zh_name, en_name FROM item WHERE zh_name LIKE ? OR en_name LIKE ? LIMIT 1",
                (f"%{clean_name}%", f"%{clean_name}%"),
            )
        if not row:
            unmatched.append(line)
            continue

        r_dict = dict(row)
        tid = int(r_dict["type_id"])
        ex = existing_by_key.get((tid, int(is_bpo), me, te))
        ex_qty = int(ex.get("quantity", 0)) if ex else 0
        diff_status = "new" if not ex else ("same" if ex_qty == qty else "update")
        items.append(
            {
                "type_id": tid,
                "name": r_dict.get("zh_name") or r_dict.get("en_name") or clean_name,
                "is_bpo": is_bpo,
                "me_level": me,
                "te_level": te,
                "runs": runs,
                "quantity": qty,
                "existing_id": int(ex["id"]) if ex else None,
                "existing_qty": ex_qty,
                "diff_status": diff_status,
            }
        )

    return {"hangar_id": hangar_id, "items": items, "unmatched": unmatched}


@router.post("/blueprints/import-apply")
def apply_blueprint_import(payload: dict[str, Any]) -> dict[str, Any]:
    """将审核后的蓝图清单批量入库或更新。"""
    _ensure_tables()
    from services import blueprint_inventory_service as bp_svc

    hangar_id = int(payload.get("hangar_id") or 1)
    mode = str(payload.get("mode", "incremental") or "incremental")
    items = payload.get("items") or []
    db = get_db()
    applied = 0
    for it in items:
        try:
            tid = int(it["type_id"])
        except (KeyError, TypeError, ValueError):
            continue
        is_bpo = bool(it.get("is_bpo", True))
        me = max(0, min(10, int(it.get("me_level", 0) or 0)))
        te = max(0, min(20, int(it.get("te_level", 0) or 0)))
        runs = max(1, int(it.get("runs", 1) or 1))
        qty = max(1, int(it.get("quantity", 1) or 1))
        ex_id = it.get("existing_id")
        if ex_id and mode == "overwrite":
            db.execute_write(
                "user",
                "UPDATE user_blueprints SET quantity = ?, runs = ?, me_level = ?, te_level = ? WHERE id = ?",
                (qty, runs, me, te, int(ex_id)),
            )
            applied += 1
        elif ex_id and mode == "incremental":
            db.execute_write(
                "user",
                "UPDATE user_blueprints SET quantity = quantity + ? WHERE id = ?",
                (qty, int(ex_id)),
            )
            applied += 1
        else:
            bp_svc.add_blueprint(
                hangar_id=hangar_id,
                blueprint_type_id=tid,
                is_bpo=is_bpo,
                me_level=me,
                te_level=te,
                runs=runs,
                quantity=qty,
                notes="剪贴板导入",
            )
            applied += 1
    if applied > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "import_blueprints", "hangar_id": hangar_id, "applied": applied},
        )
    return {"ok": True, "hangar_id": hangar_id, "mode": mode, "applied": applied}
