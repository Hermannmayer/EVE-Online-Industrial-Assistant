"""个人与军团 ESI 资产/蓝图预览聚合及落库同步路由。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.container import get_container
from core.logger import log
from services.esi import esi_oauth_service
from services.infra import name_resolver
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, get_event_bus
from services.storage import blueprint_inventory_service, hangar_service

from .schemas import _ensure_tables, _normalize_import_mode

router = APIRouter()


def _resolve_type_names(type_ids: set[int]) -> dict[int, str]:
    clean_ids = sorted(tid for tid in type_ids if tid > 0)
    if not clean_ids:
        return {}
    try:
        conn = get_container().db.direct_connect("ref")
        try:
            return name_resolver.resolve_item_names_batch(conn, clean_ids)
        finally:
            conn.close()
    except Exception:
        log.debug("ESI 预览补齐物品名称失败", exc_info=True)
        return {}


def _resolve_station_names(loc_ids: set[int]) -> dict[int, str]:
    npc_ids = {int(lid) for lid in loc_ids if 0 < int(lid) < 1_000_000_000_000}
    if not npc_ids:
        return {}
    try:
        raw = name_resolver.resolve_stations_by_ids(npc_ids)
        return {int(k): str(v[0] or f"位置 {k}") for k, v in raw.items()}
    except Exception:
        log.debug("ESI 预览补齐空间站名称失败", exc_info=True)
        return {}


def _division_label(loc_flag: str, divisions: dict[str, str]) -> str:
    if not loc_flag:
        return "主仓库"
    if loc_flag in divisions:
        return divisions[loc_flag]
    if loc_flag == "Hangar":
        return "个人机库"
    if loc_flag == "AssetSafety":
        return "资产安全包裹"
    return loc_flag


def _fetch_and_group(
    *,
    scope: str,
    kind: str,
    char_id: int | None,
) -> dict[str, Any]:
    is_corp = scope == "corp"
    if kind == "blueprints":
        res = (
            esi_oauth_service.fetch_corp_blueprints(char_id)
            if is_corp
            else esi_oauth_service.fetch_personal_blueprints(char_id)
        )
    else:
        res = (
            esi_oauth_service.fetch_corp_assets(char_id)
            if is_corp
            else esi_oauth_service.fetch_personal_assets(char_id)
        )

    if not res.get("ok"):
        return {
            "ok": False,
            "scope": scope,
            "kind": kind,
            "char_id": res.get("character_id") or char_id,
            "corp_id": res.get("corporation_id"),
            "groups": [],
            "error": str(res.get("error") or "拉取 ESI 数据失败"),
            "error_code": res.get("error_code"),
        }

    raw_items: list[dict[str, Any]] = list(res.get("items") or [])
    divisions: dict[str, str] = dict(res.get("divisions") or {})
    type_ids = {int(it.get("type_id") or 0) for it in raw_items if int(it.get("type_id") or 0) > 0}
    loc_ids = {int(it.get("location_id") or 0) for it in raw_items if int(it.get("location_id") or 0) > 0}
    type_names = _resolve_type_names(type_ids)
    station_names = _resolve_station_names(loc_ids)

    grouped: dict[str, dict[str, Any]] = {}
    for raw in raw_items:
        tid = int(raw.get("type_id") or 0)
        lid = int(raw.get("location_id") or 0)
        if tid <= 0:
            continue
        loc_flag = str(raw.get("location_flag") or "Hangar")
        div_label = _division_label(loc_flag, divisions)
        key = f"{lid}:{loc_flag}"
        loc_name = station_names.get(lid) or (f"建筑/容器 #{lid}" if lid > 0 else "未知位置")
        bucket = grouped.get(key)
        if bucket is None:
            label = f"{loc_name} · {div_label}" if is_corp else loc_name
            bucket = {
                "key": key,
                "label": label,
                "location_id": lid,
                "location_name": loc_name,
                "division": div_label,
                "location_flag": loc_flag,
                "count": 0,
                "items": [],
            }
            grouped[key] = bucket

        t_name = type_names.get(tid) or str(tid)
        if kind == "blueprints":
            rq = raw.get("quantity")
            rr = raw.get("runs")
            raw_qty = int(rq) if rq is not None else 1
            raw_runs = int(rr) if rr is not None else -1
            is_bpo = raw_qty == -1 or raw_runs == -1
            item_entry: dict[str, Any] = {
                "item_id": int(raw.get("item_id") or 0),
                "type_id": tid,
                "blueprint_type_id": tid,
                "name": t_name,
                "is_bpo": is_bpo,
                "me_level": int(raw.get("material_efficiency") or 0),
                "te_level": int(raw.get("time_efficiency") or 0),
                "runs": 0 if is_bpo else max(1, raw_runs),
                "quantity": 1 if raw_qty < 0 else max(1, raw_qty),
                "location_flag": loc_flag,
            }
        else:
            item_entry = {
                "item_id": int(raw.get("item_id") or 0),
                "type_id": tid,
                "name": t_name,
                "quantity": max(0, int(raw.get("quantity") or 0)),
                "is_singleton": bool(raw.get("is_singleton")),
                "location_flag": loc_flag,
            }
        bucket["items"].append(item_entry)
        bucket["count"] += 1

    groups = sorted(grouped.values(), key=lambda g: (-int(g["count"]), str(g["label"])))
    return {
        "ok": True,
        "scope": scope,
        "kind": kind,
        "char_id": res.get("character_id"),
        "corp_id": res.get("corporation_id"),
        "groups": groups,
    }


@router.get("/esi/preview")
def preview_esi_inventory(
    scope: str = Query(default="personal", pattern="^(personal|corp)$"),
    kind: str = Query(default="items", pattern="^(items|blueprints)$"),
    char_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """拉取个人或军团 ESI 资产/蓝图并按空间站/建筑与 CorpSAG 分部返回聚合预览树。"""
    return _fetch_and_group(scope=scope, kind=kind, char_id=char_id)


def _apply_items_preserve_cost(hangar_id: int, aggregated_qty: dict[int, int], mode: str) -> int:
    """将聚合后的物品数量写入机库；保留原 ``cost_price``，合并重复行，``full`` 模式下移除未出现的条目。"""
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    applied = 0
    with get_container().db.connect("user") as conn:
        existing_rows = conn.execute(
            "SELECT id, type_id, quantity FROM inventory_items WHERE hangar_id = ? ORDER BY id",
            (hangar_id,),
        ).fetchall()
        by_type: dict[int, list[tuple[int, int]]] = {}
        for row_id, tid_raw, qty_raw in existing_rows:
            tid_int = int(tid_raw or 0)
            by_type.setdefault(tid_int, []).append((int(row_id), int(qty_raw or 0)))

        # 合并历史遗留的重复 (hangar_id, type_id) 行，保留最小 id 行的 cost_price。
        canonical: dict[int, tuple[int, int]] = {}
        for tid_int, entries in by_type.items():
            keep_id = entries[0][0]
            total_qty = sum(q for _, q in entries)
            canonical[tid_int] = (keep_id, total_qty)
            if len(entries) > 1:
                dup_ids = [eid for eid, _ in entries[1:]]
                placeholders = ",".join("?" for _ in dup_ids)
                conn.execute(f"DELETE FROM inventory_items WHERE id IN ({placeholders})", tuple(dup_ids))
                conn.execute(
                    "UPDATE inventory_items SET quantity = ?, created_at = ? WHERE id = ?",
                    (total_qty, now, keep_id),
                )

        seen_tids: set[int] = set()
        for tid, qty in aggregated_qty.items():
            if tid <= 0 or qty <= 0:
                continue
            seen_tids.add(tid)
            existing = canonical.get(tid)
            if existing is not None:
                item_id, old_qty = existing
                new_qty = qty if mode == "full" else (old_qty + qty)
                conn.execute(
                    "UPDATE inventory_items SET quantity = ?, created_at = ? WHERE id = ?",
                    (new_qty, now, item_id),
                )
            else:
                conn.execute(
                    "INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at) "
                    "VALUES (?, ?, ?, 0.0, ?)",
                    (hangar_id, tid, qty, now),
                )
            applied += 1

        if mode == "full":
            stale_ids = [item_id for tid_int, (item_id, _) in canonical.items() if tid_int not in seen_tids]
            for start in range(0, len(stale_ids), 500):
                batch = stale_ids[start : start + 500]
                placeholders = ",".join("?" for _ in batch)
                conn.execute(f"DELETE FROM inventory_items WHERE id IN ({placeholders})", tuple(batch))
                applied += len(batch)
    return applied


def _extract_esi_item_id_from_notes(notes: str) -> int:
    marker = ":id="
    if marker not in notes:
        return 0
    tail = notes.rsplit(marker, 1)[1].strip()
    digits = []
    for ch in tail:
        if ch.isdigit():
            digits.append(ch)
        else:
            break
    return int("".join(digits)) if digits else 0


def _apply_blueprints_transactional(
    *,
    hangar_id: int,
    scope: str,
    mode: str,
    chosen_groups: list[dict[str, Any]],
) -> tuple[int, int]:
    """在单一数据库事务内按 ``esi_item_id``（或属性键）upsert 去重蓝图；``full`` 模式清理未出现的 ESI 蓝图。"""
    applied = 0
    skipped = 0
    prefix = f"ESI:{scope}:"
    with get_container().db.connect("user") as conn:
        existing_rows = conn.execute(
            "SELECT id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes "
            "FROM user_blueprints WHERE hangar_id = ? ORDER BY id",
            (hangar_id,),
        ).fetchall()
        by_esi_id: dict[int, int] = {}
        by_attr_key: dict[tuple[int, int, int, int, bool, int], int] = {}
        esi_scoped_ids: set[int] = set()
        for row in existing_rows:
            row_id = int(row[0])
            bp_tid = int(row[1] or 0)
            is_bpo = bool(row[2])
            me = int(row[3] or 0)
            te = int(row[4] or 0)
            runs = int(row[5] or 0)
            notes = str(row[7] or "")
            if notes.startswith(prefix):
                esi_scoped_ids.add(row_id)
            esi_id = _extract_esi_item_id_from_notes(notes)
            if esi_id > 0:
                by_esi_id[esi_id] = row_id
            attr_key = (hangar_id, bp_tid, me, te, is_bpo, runs)
            by_attr_key.setdefault(attr_key, row_id)

        touched_ids: set[int] = set()
        for grp in chosen_groups:
            division = str(grp.get("division") or "")
            for bp in grp.get("items") or []:
                bp_tid = int(bp.get("blueprint_type_id") or 0)
                if bp_tid <= 0:
                    skipped += 1
                    continue
                is_bpo = bool(bp.get("is_bpo"))
                me = int(bp.get("me_level") or 0)
                te = int(bp.get("te_level") or 0)
                runs = 0 if is_bpo else max(1, int(bp.get("runs") or 1))
                qty = max(1, int(bp.get("quantity") or 1))
                esi_item_id = int(bp.get("item_id") or 0)
                notes = f"ESI:{scope}:{division}" + (f":id={esi_item_id}" if esi_item_id > 0 else "")

                attr_key = (hangar_id, bp_tid, me, te, is_bpo, runs)
                existing_id = by_esi_id.get(esi_item_id) if esi_item_id > 0 else None
                if existing_id is None:
                    existing_id = by_attr_key.get(attr_key)

                if existing_id is not None:
                    blueprint_inventory_service.update_blueprint(
                        existing_id,
                        conn=conn,
                        is_bpo=is_bpo,
                        me_level=me,
                        te_level=te,
                        runs=runs,
                        quantity=qty,
                        notes=notes,
                    )
                    touched_ids.add(existing_id)
                else:
                    new_id = blueprint_inventory_service.add_blueprint(
                        hangar_id=hangar_id,
                        blueprint_type_id=bp_tid,
                        is_bpo=is_bpo,
                        me_level=me,
                        te_level=te,
                        runs=runs,
                        quantity=qty,
                        notes=notes,
                        cost_per_run=0.0,
                        conn=conn,
                    )
                    if new_id > 0:
                        if esi_item_id > 0:
                            by_esi_id[esi_item_id] = new_id
                        by_attr_key[attr_key] = new_id
                        touched_ids.add(new_id)
                applied += 1

        if mode == "full":
            stale_ids = sorted(esi_scoped_ids - touched_ids)
            for stale_id in stale_ids:
                blueprint_inventory_service.delete_blueprint(stale_id, conn=conn)
                applied += 1
    return applied, skipped


def _apply_groups_to_hangar(
    *,
    hangar_id: int,
    scope: str,
    kind: str,
    mode: str,
    chosen_groups: list[dict[str, Any]],
) -> dict[str, Any]:
    if not chosen_groups:
        return {"ok": True, "applied": 0, "skipped": 0, "message": "未选中任何可同步的分组"}

    if kind == "blueprints":
        applied, skipped = _apply_blueprints_transactional(
            hangar_id=hangar_id,
            scope=scope,
            mode=mode,
            chosen_groups=chosen_groups,
        )
        if applied > 0:
            get_event_bus().publish(
                EVENT_INVENTORY_CHANGED,
                {"action": "esi_import_blueprints", "scope": scope, "hangar_id": hangar_id, "applied": applied},
            )
        return {
            "ok": True,
            "applied": applied,
            "skipped": skipped,
            "message": f"已同步 {applied} 张蓝图到机库 #{hangar_id}" + (f"（跳过 {skipped}）" if skipped else ""),
        }

    aggregated_qty: dict[int, int] = {}
    skipped = 0
    for grp in chosen_groups:
        for it in grp.get("items") or []:
            tid = int(it.get("type_id") or 0)
            qty = int(it.get("quantity") or 0)
            if tid <= 0 or qty <= 0:
                skipped += 1
                continue
            aggregated_qty[tid] = aggregated_qty.get(tid, 0) + qty

    applied = _apply_items_preserve_cost(hangar_id, aggregated_qty, mode)
    if applied > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "esi_import_items", "scope": scope, "hangar_id": hangar_id, "applied": applied},
        )
    return {
        "ok": True,
        "applied": applied,
        "skipped": skipped,
        "message": f"已同步 {len(aggregated_qty)} 种物品（变更 {applied} 项，已保留原有成本价）到机库 #{hangar_id}",
    }


@router.post("/esi/apply")
def apply_esi_inventory(payload: dict[str, Any]) -> dict[str, Any]:
    """将选中的 ESI 预览分组落库到指定本地共享机库（已存在物品严格保留原 cost_price）。"""
    _ensure_tables()
    scope = str(payload.get("scope") or "personal").strip().lower()
    if scope not in ("personal", "corp"):
        raise HTTPException(status_code=400, detail="scope 必须为 personal 或 corp")
    kind = str(payload.get("kind") or "items").strip().lower()
    if kind not in ("items", "blueprints"):
        raise HTTPException(status_code=400, detail="kind 必须为 items 或 blueprints")
    mode = _normalize_import_mode(payload.get("mode"), default="incremental")
    try:
        hangar_id = int(payload["hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id") from exc

    char_id_raw = payload.get("char_id")
    char_id = int(char_id_raw) if char_id_raw not in (None, "", 0) else None
    group_keys_raw = payload.get("group_keys") or []
    selected_keys = {str(k) for k in group_keys_raw if str(k).strip()}

    preview = _fetch_and_group(scope=scope, kind=kind, char_id=char_id)
    if not preview.get("ok"):
        return {
            "ok": False,
            "applied": 0,
            "skipped": 0,
            "message": str(preview.get("error") or "ESI 拉取失败，未写入本地机库"),
            "error_code": preview.get("error_code"),
        }

    chosen_groups = [
        g for g in preview.get("groups") or [] if (not selected_keys or str(g.get("key")) in selected_keys)
    ]
    return _apply_groups_to_hangar(
        hangar_id=hangar_id,
        scope=scope,
        kind=kind,
        mode=mode,
        chosen_groups=chosen_groups,
    )


@router.post("/esi/sync-hangar")
def sync_bound_hangar(payload: dict[str, Any]) -> dict[str, Any]:
    """按机库已持久化的 `esi_binding` 拉取对应资产/蓝图并落库；manual 模式拒绝覆盖。"""
    _ensure_tables()
    try:
        hangar_id = int(payload["hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id") from exc

    kind = str(payload.get("kind") or "items").strip().lower()
    if kind not in ("items", "blueprints"):
        raise HTTPException(status_code=400, detail="kind 必须为 items 或 blueprints")
    mode = _normalize_import_mode(payload.get("mode"), default="full")

    binding = hangar_service.get_hangar_esi_binding(hangar_id)
    bind_mode = str(binding.get("mode") or "manual").strip().lower()
    if bind_mode == "manual":
        return {
            "ok": False,
            "applied": 0,
            "skipped": 0,
            "error_code": "manual_mode",
            "message": "该机库当前为手动模式，未绑定 ESI 仓库/分部，已拒绝覆盖同步。",
        }

    char_id = int(binding["char_id"]) if binding.get("char_id") else None
    target_loc = int(binding["location_id"]) if binding.get("location_id") else None
    target_div = str(binding.get("division") or "").strip()

    preview = _fetch_and_group(scope=bind_mode, kind=kind, char_id=char_id)
    if not preview.get("ok"):
        return {
            "ok": False,
            "applied": 0,
            "skipped": 0,
            "message": str(preview.get("error") or "ESI 拉取失败，未写入本地机库"),
            "error_code": preview.get("error_code"),
        }

    matched_groups: list[dict[str, Any]] = []
    for grp in preview.get("groups") or []:
        if target_loc and int(grp.get("location_id") or 0) != target_loc:
            continue
        if bind_mode == "corp" and target_div:
            loc_flag = str(grp.get("location_flag") or "")
            div_label = str(grp.get("division") or "")
            if target_div not in (loc_flag, div_label):
                continue
        matched_groups.append(grp)

    if not matched_groups:
        return {
            "ok": True,
            "applied": 0,
            "skipped": 0,
            "binding": binding,
            "message": "未在 ESI 返回数据中匹配到该机库绑定的位置/分部，本地库存保持不变。",
        }

    result = _apply_groups_to_hangar(
        hangar_id=hangar_id,
        scope=bind_mode,
        kind=kind,
        mode=mode,
        chosen_groups=matched_groups,
    )
    result["binding"] = binding
    return result
