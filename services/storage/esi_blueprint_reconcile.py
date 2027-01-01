"""ESI 蓝图三级智能认领与手工/ESI 重复蓝图无损去重合并服务。"""

from __future__ import annotations

from typing import Any

from core.container import get_container
from core.logger import log
from services.storage import blueprint_inventory_service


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


def ensure_bp_esi_columns(conn: Any) -> None:
    """确保 `user_blueprints` 具有 `esi_item_id` 与 `esi_source` 列（兼容精简旧库测试桩）。"""
    try:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(user_blueprints)").fetchall()}
        if "esi_item_id" not in cols:
            conn.execute("ALTER TABLE user_blueprints ADD COLUMN esi_item_id INTEGER")
        if "esi_source" not in cols:
            conn.execute("ALTER TABLE user_blueprints ADD COLUMN esi_source TEXT")
    except Exception:
        log.debug("补齐 user_blueprints ESI 列跳过", exc_info=True)


def apply_blueprints_smart_reconcile(
    *,
    hangar_id: int,
    scope: str,
    mode: str,
    chosen_groups: list[dict[str, Any]],
) -> tuple[int, int]:
    """在单一数据库事务内执行三级智能认领落库（L1 ESI ID → L2 精确属性认领 → L3 BPO 升级认领）。"""
    applied = 0
    skipped = 0
    prefix = f"ESI:{scope}:"
    with get_container().db.connect("user") as conn:
        ensure_bp_esi_columns(conn)
        existing_rows = conn.execute(
            "SELECT id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes, esi_item_id "
            "FROM user_blueprints WHERE hangar_id = ? ORDER BY id",
            (hangar_id,),
        ).fetchall()

        by_esi_id: dict[int, int] = {}
        unbound_by_attr: dict[tuple[int, bool, int, int, int], list[int]] = {}
        unbound_bpo_by_tid: dict[int, list[tuple[int, int, int]]] = {}
        esi_scoped_ids: set[int] = set()

        for row in existing_rows:
            row_id = int(row[0])
            bp_tid = int(row[1] or 0)
            is_bpo = bool(row[2])
            me = int(row[3] or 0)
            te = int(row[4] or 0)
            runs = int(row[5] or 0)
            notes = str(row[7] or "")
            col_esi_id = int(row[8] or 0) if len(row) > 8 and row[8] is not None else 0
            if notes.startswith(prefix):
                esi_scoped_ids.add(row_id)
            esi_id = col_esi_id if col_esi_id > 0 else _extract_esi_item_id_from_notes(notes)
            if esi_id > 0:
                by_esi_id[esi_id] = row_id
            else:
                unbound_by_attr.setdefault((bp_tid, is_bpo, me, te, runs), []).append(row_id)
                if is_bpo:
                    unbound_bpo_by_tid.setdefault(bp_tid, []).append((row_id, me, te))

        touched_ids: set[int] = set()

        def _pick_unbound_exact(bp_tid: int, is_bpo: bool, me: int, te: int, runs: int) -> int | None:
            cands = unbound_by_attr.get((bp_tid, is_bpo, me, te, runs)) or []
            for cid in cands:
                if cid not in touched_ids:
                    return cid
            return None

        def _pick_unbound_bpo_upgrade(bp_tid: int, me: int, te: int) -> int | None:
            cands = [
                (cid, old_me, old_te)
                for cid, old_me, old_te in (unbound_bpo_by_tid.get(bp_tid) or [])
                if cid not in touched_ids and old_me <= me and old_te <= te
            ]
            if not cands:
                return None
            cands.sort(key=lambda x: ((me - x[1]) + (te - x[2]), x[0]))
            return cands[0][0]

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

                existing_id = by_esi_id.get(esi_item_id) if esi_item_id > 0 else None
                if existing_id is None:
                    existing_id = _pick_unbound_exact(bp_tid, is_bpo, me, te, runs)
                if existing_id is None and is_bpo:
                    existing_id = _pick_unbound_bpo_upgrade(bp_tid, me, te)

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
                    if esi_item_id > 0:
                        by_esi_id[esi_item_id] = existing_id
                        conn.execute(
                            "UPDATE user_blueprints SET esi_item_id = ?, esi_source = ? WHERE id = ?",
                            (esi_item_id, scope, existing_id),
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
                            conn.execute(
                                "UPDATE user_blueprints SET esi_item_id = ?, esi_source = ? WHERE id = ?",
                                (esi_item_id, scope, new_id),
                            )
                        touched_ids.add(new_id)
                applied += 1

        if mode == "full":
            stale_ids = sorted(esi_scoped_ids - touched_ids)
            for stale_id in stale_ids:
                blueprint_inventory_service.delete_blueprint(stale_id, conn=conn)
                applied += 1
    return applied, skipped


def preview_and_merge_duplicate_blueprints(
    *,
    hangar_id: int | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """检测并可选无损合并同机库内「已绑定 ESI 蓝图 + 未绑定手工旧蓝图」重复对。"""
    with get_container().db.connect("user") as conn:
        ensure_bp_esi_columns(conn)
        sql = (
            "SELECT id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, "
            "quantity, COALESCE(cost_per_run, 0), COALESCE(notes, ''), esi_item_id "
            "FROM user_blueprints"
        )
        params: tuple[Any, ...] = ()
        if hangar_id is not None and int(hangar_id) > 0:
            sql += " WHERE hangar_id = ?"
            params = (int(hangar_id),)
        sql += " ORDER BY id"
        rows = conn.execute(sql, params).fetchall()

        esi_rows: list[dict[str, Any]] = []
        manual_rows: list[dict[str, Any]] = []
        for r in rows:
            notes = str(r[9] or "")
            col_eid = int(r[10] or 0) if r[10] is not None else 0
            eid = col_eid if col_eid > 0 else _extract_esi_item_id_from_notes(notes)
            item = {
                "id": int(r[0]),
                "hangar_id": int(r[1] or 0),
                "blueprint_type_id": int(r[2] or 0),
                "is_bpo": bool(r[3]),
                "me_level": int(r[4] or 0),
                "te_level": int(r[5] or 0),
                "runs": int(r[6] or 0),
                "quantity": int(r[7] or 1),
                "cost_per_run": float(r[8] or 0.0),
                "esi_item_id": eid,
            }
            if eid > 0:
                esi_rows.append(item)
            else:
                manual_rows.append(item)

        used_manual_ids: set[int] = set()
        used_esi_ids: set[int] = set()
        pairs: list[dict[str, Any]] = []
        for er in esi_rows:
            if er["id"] in used_esi_ids:
                continue
            cand: dict[str, Any] | None = None
            for mr in manual_rows:
                if mr["id"] in used_manual_ids:
                    continue
                if (
                    mr["hangar_id"] != er["hangar_id"]
                    or mr["blueprint_type_id"] != er["blueprint_type_id"]
                    or mr["is_bpo"] != er["is_bpo"]
                ):
                    continue
                if er["is_bpo"]:
                    if mr["me_level"] <= er["me_level"] and mr["te_level"] <= er["te_level"]:
                        cand = mr
                        break
                elif mr["me_level"] == er["me_level"] and mr["te_level"] == er["te_level"] and mr["runs"] == er["runs"]:
                    cand = mr
                    break
            if cand is None:
                continue
            used_esi_ids.add(er["id"])
            used_manual_ids.add(cand["id"])
            pairs.append(
                {
                    "hangar_id": er["hangar_id"],
                    "blueprint_type_id": er["blueprint_type_id"],
                    "is_bpo": er["is_bpo"],
                    "keep_esi_id": er["id"],
                    "esi_item_id": er["esi_item_id"],
                    "remove_manual_id": cand["id"],
                    "inherit_cost_per_run": cand["cost_per_run"]
                    if cand["cost_per_run"] > 0 and er["cost_per_run"] <= 0
                    else er["cost_per_run"],
                    "manual_me_te_runs": [cand["me_level"], cand["te_level"], cand["runs"]],
                    "esi_me_te_runs": [er["me_level"], er["te_level"], er["runs"]],
                }
            )

        if dry_run or not pairs:
            return {"ok": True, "dry_run": bool(dry_run), "merged": 0, "pairs": pairs}

        has_pbb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='plan_blueprint_bindings'"
        ).fetchone()
        has_plans = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='production_plans'"
        ).fetchone()

        merged = 0
        for pair in pairs:
            keep_id = int(pair["keep_esi_id"])
            drop_id = int(pair["remove_manual_id"])
            new_cost = float(pair["inherit_cost_per_run"] or 0.0)
            if new_cost > 0:
                conn.execute(
                    "UPDATE user_blueprints SET cost_per_run = ? WHERE id = ? AND COALESCE(cost_per_run, 0) <= 0",
                    (new_cost, keep_id),
                )
            if has_pbb:
                rows_pbb = conn.execute(
                    "SELECT plan_id, runs_used FROM plan_blueprint_bindings WHERE blueprint_id = ?",
                    (drop_id,),
                ).fetchall()
                for plan_id, runs_used in rows_pbb:
                    exists = conn.execute(
                        "SELECT 1 FROM plan_blueprint_bindings WHERE plan_id = ? AND blueprint_id = ?",
                        (int(plan_id), keep_id),
                    ).fetchone()
                    if exists:
                        conn.execute(
                            "DELETE FROM plan_blueprint_bindings WHERE plan_id = ? AND blueprint_id = ?",
                            (int(plan_id), drop_id),
                        )
                    else:
                        conn.execute(
                            "UPDATE plan_blueprint_bindings SET blueprint_id = ? WHERE plan_id = ? AND blueprint_id = ?",
                            (keep_id, int(plan_id), drop_id),
                        )
                        _ = runs_used
            if has_plans:
                conn.execute(
                    "UPDATE production_plans SET assigned_blueprint_id = ? WHERE assigned_blueprint_id = ?",
                    (keep_id, drop_id),
                )
            conn.execute("DELETE FROM user_blueprints WHERE id = ?", (drop_id,))
            merged += 1
        conn.commit()

    return {"ok": True, "dry_run": False, "merged": merged, "pairs": pairs}
