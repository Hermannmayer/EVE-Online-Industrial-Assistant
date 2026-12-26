"""生产计划子项成本快照固化与已完成子项的清理。"""

from __future__ import annotations

from core.constants import PLAN_TERMINAL_STATUSES
from core.logger import log
from services.industry.plan_bp_binding import _clear_plan_bindings, _placeholders
from services.industry.plan_execution.runtime import _container


def _no_other_active_mother(conn, plan_id: int, group_number: int) -> bool:
    """同组是否已没有别的活跃 level-0 行（本行刚置为 completed，自然不计入）。

    部分启动会把一条母项拆成「已启动 / 未启动」两半（同组两条 `sub_level=0`）。
    只清一次会让仍在跑的那半失去「子项制造价」的成本口径（见
    `services.industry.plan_metrics.mother_subitem_cost_map`），故必须等两半都结束。
    """
    row = conn.execute(
        "SELECT COUNT(*) FROM production_plans WHERE group_number=? AND sub_level=0 "
        f"AND id<>? AND status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})",
        (group_number, plan_id, *PLAN_TERMINAL_STATUSES),
    ).fetchone()
    return not (row and row[0])


def _load_plan_row(plan_id: int) -> dict | None:
    """按 id 读一行计划（dict；不存在 → None）。"""
    with _container().db.connect("user") as conn:
        cur = conn.execute("SELECT * FROM production_plans WHERE id=?", (plan_id,))
        cols = [d[0] for d in cur.description]
        row = cur.fetchone()
    return dict(zip(cols, row, strict=False)) if row else None


def _child_reference_mother_ids(conn, child: dict) -> set[int]:
    """引用该子项行的所有母项 id：`source_mother_ids` 优先，旧行按同组更低层级兜底。"""
    ids: set[int] = set()
    raw = str(child.get("source_mother_ids") or "")
    ids.update(int(x) for x in raw.split(",") if x.strip().isdigit())
    gid = int(child.get("group_number") or 0)
    level = int(child.get("sub_level") or 0)
    if gid and level > 0:
        rows = conn.execute(
            "SELECT id FROM production_plans WHERE group_number=? AND sub_level<? AND sub_level>=0",
            (gid, level),
        ).fetchall()
        ids.update(int(r[0]) for r in rows)
    return ids


def _subitem_snapshot_entries(children: list[dict]) -> dict[int, dict]:
    """子项行 → 母项 snapshot 条目 ``{product_type_id: {unit_cost, covered_qty}}``。

    口径与读端 `plan_metrics.mother_subitem_cost_map` 的现算一致：
    整线制造价（材料 + 作业费）÷ 子项产线实际产出量；拿不到产出量时 covered_qty=None
    （读端按「覆盖全部需求」处理，与旧口径同义）。
    同型多行（部分启动拆出的两半）合并：成本求和、产出量求和后再摊成单件价。
    单行评分失败只跳过该行（记日志），不阻断删除。
    """
    from services.esi.char_config_resolver import resolve_char_config
    from services.industry.plan_job_kinds import normalize as normalize_activity
    from services.industry.plan_metrics import child_manufacturing_cost
    from services.storage.blueprint_reader import plan_output_qty

    totals: dict[int, float] = {}
    covered: dict[int, float | None] = {}
    with _container().db.connect("ref", "bp") as bp_conn:
        for child in children:
            type_id = int(child.get("product_type_id") or 0)
            if not type_id:
                continue
            try:
                char_config = resolve_char_config(char_name=str(child.get("char_name") or "").strip()) or {}
                metrics = _container().scoring_service().calculate_plan_metrics(child, char_config)
                output_qty = plan_output_qty(bp_conn, child, activity=normalize_activity(child.get("activity")))
                total_cost = child_manufacturing_cost(child, metrics)
            except Exception:
                log.exception("固化子项成本失败 plan=%s（跳过，不影响删除）", child.get("id"))
                continue
            if total_cost <= 0:
                continue
            totals[type_id] = totals.get(type_id, 0.0) + float(total_cost)
            if output_qty and output_qty > 0:
                covered[type_id] = float(covered.get(type_id) or 0.0) + float(output_qty)
            else:
                covered.setdefault(type_id, None)
    entries: dict[int, dict] = {}
    for type_id, total_cost in totals.items():
        qty = covered.get(type_id)
        entries[type_id] = {
            "unit_cost": total_cost / qty if qty else total_cost,
            "covered_qty": qty,
        }
    return entries


def snapshot_subitem_costs(child_plans: list[dict], *, conn=None) -> int:
    """把子项的「单件自制成本 + 覆盖数量」固化到所有引用母项的 `subitem_cost_snapshot`。

    覆盖三条删除 / 完成路径（审计 03-11）：
      - `complete_plan`：子项完成时（自开连接提交成功后）；
      - `remove_completed_children`：母项下线自动清理前（同一事务 conn 传入）；
      - `plan_repository.delete / delete_many`：UI 手动删行前。
    多母项共享子项 → 写所有引用母项；合并规则：保留母项已有条目，同 type_id 用新值覆盖。
    失败只记日志、不抛 —— 固化是「防成本回退」的增强，不能反过来阻断删除。

    Returns: 实际更新的母项行数。
    """
    children = [p for p in child_plans if int(p.get("sub_level") or p.get("child_level") or 0) > 0]
    if not children:
        return 0
    try:
        entries = _subitem_snapshot_entries(children)
        if not entries:
            return 0
        from services.industry.plan_metrics import merge_subitem_snapshot

        def _write(c) -> int:
            mother_ids: set[int] = set()
            for child in children:
                mother_ids |= _child_reference_mother_ids(c, child)
            changed = 0
            for mother_id in sorted(mother_ids):
                row = c.execute(
                    "SELECT COALESCE(subitem_cost_snapshot, '') FROM production_plans WHERE id=?",
                    (mother_id,),
                ).fetchone()
                if row is None:
                    continue
                merged = merge_subitem_snapshot(row[0], entries)
                if merged and merged != (row[0] or ""):
                    c.execute(
                        "UPDATE production_plans SET subitem_cost_snapshot=? WHERE id=?",
                        (merged, mother_id),
                    )
                    changed += 1
            return changed

        if conn is not None:
            return _write(conn)
        with _container().db.connect("user") as c:
            return _write(c)
    except Exception:
        log.exception("固化子项成本到母项失败（跳过，不影响删除）")
        return 0


def remove_completed_children(group_number: int, *, conn=None) -> int:
    """清理「已无归属」的已完成子项行，返回删除数（母项结束时调用）。

    「已无归属」的判据（**全局扫，不只按组**）：
    - 行有 `source_mother_ids` → 引用它的母项**全部**结束才删。跨组共享件靠这条兜住：
      它在 A 组、被 B 组的母项引用，B 最后结束时也能清到；只按组过滤会让它永远清不掉。
    - 行没有来源记录 → 只在 `group_number` 命中触发组时删（来源不明的行不跨组误伤）。

    conn: 传入时复用调用方事务且**不提交**（`complete_plan` 在它的写事务里调用）；
    None 时自开连接并提交（UI 的删母项路径用）。
    """

    def _do(c) -> int:
        rows = c.execute(
            "SELECT id, group_number, source_mother_ids FROM production_plans "
            f"WHERE sub_level>0 AND status IN ({_placeholders(PLAN_TERMINAL_STATUSES)})",
            PLAN_TERMINAL_STATUSES,
        ).fetchall()
        if not rows:
            return 0
        active_mothers = {
            int(r[0])
            for r in c.execute(
                "SELECT id FROM production_plans WHERE sub_level=0 "
                f"AND status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})",
                PLAN_TERMINAL_STATUSES,
            ).fetchall()
        }
        to_delete: list[int] = []
        for pid, gnum, raw in rows:
            sources = {int(x) for x in str(raw or "").split(",") if x.strip().isdigit()}
            if sources:
                if sources & active_mothers:
                    continue
            elif int(gnum or 0) != int(group_number):
                continue
            to_delete.append(int(pid))
        if not to_delete:
            return 0
        child_rows: list[dict] = []
        for pid in to_delete:
            cur = c.execute("SELECT * FROM production_plans WHERE id=?", (pid,))
            cols = [d[0] for d in cur.description]
            row = cur.fetchone()
            if row is not None:
                child_rows.append(dict(zip(cols, row, strict=False)))
        if child_rows:
            snapshot_subitem_costs(child_rows, conn=c)
        for pid in to_delete:
            _clear_plan_bindings(c, pid)
        ph = ",".join("?" * len(to_delete))
        return int(c.execute(f"DELETE FROM production_plans WHERE id IN ({ph})", to_delete).rowcount)

    if conn is not None:
        return _do(conn)
    with _container().db.connect("user") as c:
        return _do(c)
