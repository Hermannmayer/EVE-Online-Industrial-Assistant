"""生产计划启动：整单预检扣料、部分启动拆分与回滚、批量启动。"""

from __future__ import annotations

import json

from core.constants import PLAN_STATUS_PENDING
from core.logger import log
from services.industry.plan_bp_binding import (
    _auto_bind_blueprints,
    _binding_shortfall,
    _blueprint_kind_violation,
    _plan_activity,
    existing_blueprint_ids,
    get_plan_binding_state,
    get_plan_runs_map,
    move_bindings,
)
from services.industry.plan_execution.runtime import _container, _now_str
from services.industry.plan_start_gate import (
    _MATERIAL_HANGAR_MISSING,
    _START_STATUS_REJECTIONS,
    MaterialRequirementError,
    _active_plans_for_material_check,
    _has_pending_children,
    _plan_status,
    check_materials,
)

_STATUS_REJECTION_EN = {
    "already_started": "Plan is already in production",
    "already_ready": "Plan is ready to deliver and cannot start again (complete it or undo the start first)",
    "already_completed": "Plan is completed; reset it to in production first",
    "no_id": "Plan not found",
}

_MATERIAL_HANGAR_MISSING_EN = (
    "No material hangar is set, so materials cannot be deducted to start. "
    "Set the material hangar in Edit plan (right-click → Edit plan) and try again: "
    "materials are deducted from that hangar and returned to the same hangar when you undo the start."
)


def _status_rejection(status: str) -> tuple[str, str]:
    from services.infra.ui_text import is_english

    code, message = _START_STATUS_REJECTIONS.get(status, ("no_id", "计划不存在"))
    if is_english():
        message = _STATUS_REJECTION_EN.get(code, message)
    return code, message


def start_plan(
    plan: dict,
    *,
    mat_hangar_id: int | None,
    allow_short: bool = False,
    allow_bp_short: bool = False,
    auto_bind: bool = True,
    char_name: str | None = None,
    facility: str | None = None,
) -> dict:
    """启动一条计划：校验 → 扣减材料 → 绑定蓝图 → 写 started_at/in_progress。

    char_name/facility: 可选，覆盖计划的人物/设施（产线启动小助手传入）。
    mat_hangar_id: 生效材料机库会写入 production_plans.mat_hangar_id，
    保证撤销时能按同一机库返还材料。

    Returns:
        {"ok": bool, "code": str, "message": str, "shortfalls": list, "plan_id": int}
    code 取值: already_started / already_ready / already_completed /
              material_hangar_missing / material_short /
              blueprint_missing / blueprint_kind / blueprint_short / requirement_failed /
              snapshot_exists / ok
    """
    from services.infra.ui_text import is_english
    from services.infra.ui_text import text as t
    from services.storage import inventory_manager

    plan_id = plan.get("id")
    if not plan_id:
        return {
            "ok": False,
            "code": "no_id",
            "message": t("计划无 id", "Plan has no id"),
            "shortfalls": [],
            "plan_id": None,
        }

    status = _plan_status(plan_id)
    if status != PLAN_STATUS_PENDING:
        code, message = _status_rejection(status)
        return {"ok": False, "code": code, "message": message, "shortfalls": [], "plan_id": plan_id}

    if not mat_hangar_id or int(mat_hangar_id) <= 0:
        return {
            "ok": False,
            "code": "material_hangar_missing",
            "message": t(_MATERIAL_HANGAR_MISSING, _MATERIAL_HANGAR_MISSING_EN),
            "shortfalls": [],
            "plan_id": plan_id,
        }

    if not allow_short:
        with _container().db.connect("user") as gate_conn:
            if _has_pending_children(gate_conn, plan):
                return {
                    "ok": False,
                    "code": "children_pending",
                    "message": t(
                        "该计划还有未完成的下级子项产线，请先完成下级子项后再启动",
                        "This plan still has unfinished child plan lines; complete the child plans before starting",
                    ),
                    "shortfalls": [],
                    "plan_id": plan_id,
                }

    reqs: list[dict] = []
    shortfalls: list[dict] = []
    short_json = ""
    try:
        reqs = check_materials(plan, mat_hangar_id, all_plans=_active_plans_for_material_check(), strict=True)
    except MaterialRequirementError:
        return {
            "ok": False,
            "code": "requirement_failed",
            "message": t(
                "材料需求计算失败，已阻止启动（详见日志）",
                "Failed to calculate material requirements; start blocked (see logs)",
            ),
            "shortfalls": [],
            "plan_id": plan_id,
        }
    shortfalls = [r for r in reqs if (r.get("missing") or 0) > 0]
    if shortfalls and not allow_short:
        return {
            "ok": False,
            "code": "material_short",
            "message": t(f"材料不足 {len(shortfalls)} 种", f"Insufficient materials ({len(shortfalls)} types)"),
            "shortfalls": shortfalls,
            "plan_id": plan_id,
        }
    if shortfalls:
        short_json = json.dumps({str(r["type_id"]): int(r["missing"]) for r in shortfalls}, ensure_ascii=False)

    plan_parallels = max(int(plan.get("parallels") or 1), 1)
    plan_runs = max(int(plan.get("runs") or 1), 1)
    binding = get_plan_binding_state(plan_id)
    bound_ids = binding["bound"]
    auto_bound = False
    if not bound_ids and auto_bind:
        picks = _auto_bind_blueprints(plan)
        if picks:
            bound_ids = picks
            auto_bound = True
    assigned_bp = None
    bp_short_warn = ""
    if not bound_ids:
        from services.industry.plan_job_kinds import RULE_BPC_RUNS, RULE_BPO_ONLY, input_blueprint_rule

        with _container().db.connect("user") as conn:
            unbound_activity = _plan_activity(conn, plan_id, str(plan.get("activity") or ""))
        unbound_rule = input_blueprint_rule(unbound_activity)
        if unbound_rule in (RULE_BPO_ONLY, RULE_BPC_RUNS):
            return {
                "ok": False,
                "code": "blueprint_missing",
                "message": (
                    t(
                        "未绑定输入蓝图：拷贝/研究必须指定一张蓝图原本（BPO）",
                        "No input blueprint bound: copying/research requires a blueprint original (BPO)",
                    )
                    if unbound_rule == RULE_BPO_ONLY
                    else t(
                        "未绑定输入蓝图：发明必须指定一张流程足够的蓝图拷贝（BPC）",
                        "No input blueprint bound: invention requires a blueprint copy (BPC) with enough runs",
                    )
                ),
                "shortfalls": [],
                "plan_id": plan_id,
            }
    if bound_ids:
        with _container().db.connect("user") as conn:
            activity = _plan_activity(conn, plan_id, str(plan.get("activity") or ""))
            kind_violation = _blueprint_kind_violation(conn, activity, bound_ids)
            runs_map = get_plan_runs_map(conn, plan_id, plan_runs)
            short = _binding_shortfall(
                conn,
                bound_ids,
                plan_parallels,
                plan_runs,
                mat_hangar_id=mat_hangar_id,
                activity=activity,
                runs_map=runs_map,
            )
        if kind_violation:
            return {
                "ok": False,
                "code": "blueprint_kind",
                "message": kind_violation,
                "shortfalls": [],
                "plan_id": plan_id,
            }
        if short and not allow_bp_short:
            return {
                "ok": False,
                "code": "blueprint_short",
                "message": short,
                "shortfalls": [],
                "plan_id": plan_id,
            }
        if short:
            bp_short_warn = t(
                f"⚠ 蓝图流程不足（{short}），已强制启动；账面流程数请用全量剪贴板导入矫正",
                f"⚠ Blueprint runs insufficient ({short}); forced start. Fix the recorded run counts with a full clipboard import",
            )
            log.warning("强制启动计划 %s：%s", plan_id, short)
        assigned_bp = bound_ids[0]
    elif plan_parallels > 1 and not allow_bp_short:
        return {
            "ok": False,
            "code": "blueprint_short",
            "message": t(
                f"请先在蓝图列绑定 {plan_parallels} 张蓝图（并行 {plan_parallels} 条产线各需一张）",
                f"Bind {plan_parallels} blueprints in the Blueprint column first (each of the {plan_parallels} parallel lines needs one)",
            ),
            "shortfalls": [],
            "plan_id": plan_id,
        }

    now = _now_str()
    new_solar = inventory_manager.get_hangar_system_id(mat_hangar_id) if mat_hangar_id else None
    unit_costs = inventory_manager.get_hangar_cost_map(mat_hangar_id) if mat_hangar_id else {}

    class _StartRollback(Exception):
        def __init__(self, result: dict) -> None:
            self.result = result

    deducted_json = ""
    try:
        with _container().db.connect("user") as conn:
            cur = conn.execute(
                "UPDATE production_plans SET status='in_progress', started_at=?, "
                "assigned_blueprint_id=?, material_short=?, deducted_materials=?, "
                "char_name=COALESCE(?, char_name), facility=COALESCE(?, facility), "
                "mat_hangar_id=COALESCE(?, mat_hangar_id), solar_system_id=COALESCE(?, solar_system_id) "
                "WHERE id=? AND status='pending' AND COALESCE(deducted_materials, '')=''",
                (now, assigned_bp, short_json, deducted_json, char_name, facility, mat_hangar_id, new_solar, plan_id),
            )
            if cur.rowcount == 0:
                row = conn.execute(
                    "SELECT status, deducted_materials FROM production_plans WHERE id=?", (plan_id,)
                ).fetchone()
                if row is None:
                    return {
                        "ok": False,
                        "code": "no_id",
                        "message": t("计划不存在", "Plan not found"),
                        "shortfalls": [],
                        "plan_id": plan_id,
                    }
                status = str(row[0] or "").lower()
                if status == PLAN_STATUS_PENDING:
                    log.warning("计划 %s 残留启动扣料快照，拒绝再次启动（防覆盖快照）", plan_id)
                    return {
                        "ok": False,
                        "code": "snapshot_exists",
                        "message": t(
                            "计划残留上次启动的扣料快照，请先撤销启动或重置计划后再试",
                            "Plan still holds a material-deduction snapshot from a previous start; undo the start or reset the plan first",
                        ),
                        "shortfalls": [],
                        "plan_id": plan_id,
                    }
                code, message = _status_rejection(status)
                return {"ok": False, "code": code, "message": message, "shortfalls": [], "plan_id": plan_id}

            if auto_bound and bound_ids:
                import sqlite3

                try:
                    clean_bids = [int(b) for b in bound_ids if int(b) > 0]
                    bpo_map: dict[int, bool] = {}
                    conflict_bids: set[int] = set()
                    if clean_bids:
                        ph = ",".join("?" for _ in clean_bids)
                        for r_bid, r_bpo in conn.execute(
                            f"SELECT id, is_bpo FROM user_blueprints WHERE id IN ({ph})",
                            clean_bids,
                        ).fetchall():
                            bpo_map[int(r_bid)] = bool(r_bpo)
                        non_bpo_ids = [b for b in clean_bids if b in bpo_map and not bpo_map[b]]
                        if non_bpo_ids:
                            cph = ",".join("?" for _ in non_bpo_ids)
                            for (c_bid,) in conn.execute(
                                f"SELECT DISTINCT b.blueprint_id FROM plan_blueprint_bindings b "
                                f"JOIN production_plans pp ON pp.id=b.plan_id "
                                f"WHERE b.blueprint_id IN ({cph}) AND b.plan_id<>? "
                                f"AND pp.status NOT IN ('completed', 'done', 'cancelled')",
                                (*non_bpo_ids, plan_id),
                            ).fetchall():
                                conflict_bids.add(int(c_bid))
                    for bid in bound_ids:
                        if int(bid) in conflict_bids:
                            raise _StartRollback(
                                {
                                    "ok": False,
                                    "code": "blueprint_conflict",
                                    "message": t(
                                        "自动绑定的蓝图已被其他活跃计划占用，请重试",
                                        "Auto-bound blueprint is occupied by another active plan",
                                    ),
                                    "shortfalls": [],
                                    "plan_id": plan_id,
                                }
                            )
                    conn.execute("DELETE FROM plan_blueprint_bindings WHERE plan_id=?", (plan_id,))
                    for bid in bound_ids:
                        conn.execute(
                            "INSERT OR REPLACE INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?,?,?)",
                            (plan_id, int(bid), plan_runs),
                        )
                except _StartRollback:
                    raise
                except sqlite3.OperationalError as exc:
                    if "no such table" not in str(exc).lower():
                        log.exception("自动绑定写入关联表失败 plan_id=%s", plan_id)
                        raise _StartRollback(
                            {
                                "ok": False,
                                "code": "start_failed",
                                "message": t(
                                    "自动绑定蓝图失败，已回滚启动",
                                    "Failed to save auto-bound blueprints; start rolled back",
                                ),
                                "shortfalls": [],
                                "plan_id": plan_id,
                            }
                        ) from exc
                    log.debug("旧库无 plan_blueprint_bindings 表，跳过自动绑定写入 plan_id=%s", plan_id)
                except Exception as exc:
                    log.exception("自动绑定写入关联表失败 plan_id=%s", plan_id)
                    raise _StartRollback(
                        {
                            "ok": False,
                            "code": "start_failed",
                            "message": t(
                                "自动绑定蓝图失败，已回滚启动",
                                "Failed to save auto-bound blueprints; start rolled back",
                            ),
                            "shortfalls": [],
                            "plan_id": plan_id,
                        }
                    ) from exc

            if mat_hangar_id:
                from services.market.financial_cost_bridge import is_esi_bound_hangar

                mat_esi_bound = is_esi_bound_hangar(mat_hangar_id)
                deducted_snapshot: dict[str, int] = {}
                cost_total = 0.0
                snapshot_units: dict[str, float] = {}
                for r in reqs:
                    tid = int(r["type_id"])
                    need_qty = int(r["need"] or 0)
                    unit_cost = float(unit_costs.get(tid, 0.0))
                    if mat_esi_bound:
                        if need_qty > 0:
                            cost_total += unit_cost * need_qty
                            snapshot_units[str(tid)] = round(unit_cost, 4)
                    else:
                        deducted = inventory_manager.deduct_item(mat_hangar_id, r["type_id"], r["need"], conn=conn)
                        if deducted > 0:
                            deducted_snapshot[str(r["type_id"])] = deducted
                            cost_total += unit_cost * deducted
                            snapshot_units[str(tid)] = round(unit_cost, 4)
                        gap_qty = max(0, need_qty - deducted)
                        if gap_qty > 0 and allow_short:
                            gap_unit = unit_cost
                            if gap_unit <= 0:
                                gap_unit = float(inventory_manager.get_item_price(tid) or 0.0)
                            cost_total += gap_unit * gap_qty
                            if str(tid) not in snapshot_units and gap_unit > 0:
                                snapshot_units[str(tid)] = round(gap_unit, 4)
                deducted_json = "" if mat_esi_bound else json.dumps(deducted_snapshot, ensure_ascii=False)
                cost_snapshot_json = json.dumps(
                    {
                        "total": round(cost_total, 2),
                        "unit": snapshot_units,
                    },
                    ensure_ascii=False,
                )
                conn.execute(
                    "UPDATE production_plans SET deducted_materials=?, material_cost_snapshot=? WHERE id=?",
                    (deducted_json, cost_snapshot_json, plan_id),
                )

    except _StartRollback as rb:
        return rb.result
    if is_english():
        message = "Plan started"
        if shortfalls:
            message += f"; {len(shortfalls)} material types short (marked for restock)"
        if auto_bound:
            message += "; blueprints auto-bound"
        if mat_hangar_id and mat_esi_bound:
            message += "; material hangar is ESI-bound (cost snapshot locked, stock maintained by ESI)"
    else:
        message = "计划已启动"
        if shortfalls:
            message += f"，材料缺口 {len(shortfalls)} 种已标记待补"
        if auto_bound:
            message += "，已自动绑定蓝图"
        if mat_hangar_id and mat_esi_bound:
            message += "；材料机库已绑定 ESI，已锁定成本快照，库存数量由 ESI 同步维护"
    if bp_short_warn:
        message += f"\n{bp_short_warn}"
    absorbed_job_ids: list[int] = []
    try:
        from services.industry import esi_job_matching

        absorbed_job_ids = esi_job_matching.try_absorb_cached_esi_jobs_for_plan(int(plan_id))
    except Exception:
        log.debug("启动计划后自动吸纳缓存 ESI 作业跳过 plan_id=%s", plan_id, exc_info=True)
    return {
        "ok": True,
        "code": "ok",
        "message": message,
        "shortfalls": shortfalls,
        "plan_id": plan_id,
        "absorbed_job_ids": absorbed_job_ids,
    }


def _rollback_split(
    plan_id: int,
    rem_id: int,
    total: int,
    src: dict,
    moved: list[int],
    *,
    split_clone: tuple[int, int, int] | None = None,
) -> None:
    """部分启动失败 → 把拆出的两行与叠放蓝图并回一条（**单事务**）。

    只在原行仍是 pending 时才动：`start_plan` 若已生效（正常路径不会），
    抹掉状态会丢真实数据。
    """
    if not rem_id:
        return
    conn = _container().db.direct_connect("user")
    try:
        try:
            if split_clone is not None:
                orig_bid, clone_bid, orig_qty = split_clone
                conn.execute(
                    "DELETE FROM plan_blueprint_bindings WHERE plan_id=? AND blueprint_id=?",
                    (rem_id, clone_bid),
                )
                conn.execute("DELETE FROM user_blueprints WHERE id=?", (clone_bid,))
                conn.execute("UPDATE user_blueprints SET quantity=? WHERE id=?", (orig_qty, orig_bid))
                moved_back = [b for b in moved if b != clone_bid]
            else:
                moved_back = moved
            move_bindings(conn, rem_id, plan_id, moved_back)
            conn.execute("DELETE FROM production_plans WHERE id=? AND status='pending'", (rem_id,))
            conn.execute(
                "UPDATE production_plans SET parallels=?, assigned_blueprint_id=? WHERE id=? AND status='pending'",
                (total, src.get("assigned_blueprint_id"), plan_id),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            log.exception("部分启动回滚失败 plan_id=%s remainder=%s", plan_id, rem_id)
    finally:
        conn.close()


def start_plan_partial(
    plan_id: int,
    lines: int,
    *,
    mat_hangar_id: int | None,
    char_name: str | None = None,
    facility: str | None = None,
    allow_short: bool = False,
    allow_bp_short: bool = False,
) -> dict:
    """部分启动：把计划拆成「已启动 lines 条」+「未启动 P−lines 条」两行，并启动前者。

    **时序必须是先拆行、后启动**：`complete_plan` 按每条绑定消耗该计划 `runs` 轮流程，
    若先启动再切走多余绑定、中途异常，就会留下「parallels=N 却挂 P 张绑定」的行，
    下线时超扣流程。先拆的最坏结果只是两条 pending 行，且有 `_rollback_split` 兜底。

    独立计划、母项（子项全部完成时）与**子项行**都可以部分启动：余量行由
    `insert_split_remainder` 照抄结构列（含 `group_number` / `sub_level`），仍是同组的子项行。

    Returns: {"ok", "code", "message", "started_lines", "remainder_plan_id", ...}
    """
    repo = _container().plan_repo
    from services.infra.ui_text import is_english
    from services.infra.ui_text import text as t

    src = repo.get_by_id(plan_id)
    if not src:
        return {"ok": False, "code": "no_id", "message": t("计划不存在", "Plan not found"), "started_lines": 0}
    total = max(int(src.get("parallels") or 1), 1)
    status = str(src.get("status") or "").lower()
    if status != "pending":
        return {
            "ok": False,
            "code": "not_pending",
            "message": t("只有待生产计划可以部分启动", "Only pending plans can be partially started"),
            "started_lines": 0,
        }
    try:
        lines = int(lines)
    except (TypeError, ValueError):
        lines = 0
    if not 1 <= lines < total:
        return {
            "ok": False,
            "code": "bad_lines",
            "message": t(f"启动条数需在 1..{total - 1} 之间", f"Lines to start must be between 1 and {total - 1}"),
            "started_lines": 0,
        }

    gate = _container().db.direct_connect("user")
    try:
        if _has_pending_children(gate, src):
            return {
                "ok": False,
                "code": "children_pending",
                "message": t(
                    "该计划还有未完成的下级子项产线，请先完成下级子项后再启动",
                    "This plan still has unfinished child plan lines; complete the child plans before starting",
                ),
                "started_lines": 0,
            }
    finally:
        gate.close()

    if not mat_hangar_id or int(mat_hangar_id) <= 0:
        return {
            "ok": False,
            "code": "material_hangar_missing",
            "message": t(_MATERIAL_HANGAR_MISSING, _MATERIAL_HANGAR_MISSING_EN),
            "started_lines": 0,
        }

    bound = list(get_plan_binding_state(plan_id).get("bound") or [])
    remainder_lines = total - lines

    split_clone: tuple[int, int, int] | None = None
    conn = _container().db.direct_connect("user")
    try:
        existing = existing_blueprint_ids(conn, bound)
        keep: list[int] = []
        moved: list[int] = []
        straddle: tuple[int, int, int] | None = None
        lines_left = lines
        qty_map: dict[int, int] = {}
        present_ids = [int(b) for b in bound if b in existing]
        if present_ids:
            ph = ",".join("?" for _ in present_ids)
            for r_bid, r_qty in conn.execute(
                f"SELECT id, COALESCE(quantity, 1) FROM user_blueprints WHERE id IN ({ph})",
                present_ids,
            ).fetchall():
                qty_map[int(r_bid)] = max(1, int(r_qty or 1))
        for bid in bound:
            if bid not in existing:
                moved.append(bid)
                continue
            if lines_left <= 0:
                moved.append(bid)
                continue
            qty = qty_map.get(int(bid), 1)
            if qty <= lines_left:
                keep.append(bid)
                lines_left -= qty
            else:
                keep.append(bid)
                straddle = (bid, qty, lines_left)
                lines_left = 0
        first_kept = keep[0] if keep else src.get("assigned_blueprint_id")
        try:
            rem_id = repo.insert_split_remainder(
                plan_id,
                parallels=remainder_lines,
                assigned_blueprint_id=(moved[0] if moved else None),
                conn=conn,
            )
            if straddle is not None:
                orig_bid, orig_qty, keep_qty = straddle
                rem_qty = orig_qty - keep_qty
                brow = conn.execute(
                    "SELECT hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, notes, cost_per_run "
                    "FROM user_blueprints WHERE id=?",
                    (orig_bid,),
                ).fetchone()
                if brow is not None and rem_qty > 0:
                    conn.execute("UPDATE user_blueprints SET quantity=? WHERE id=?", (keep_qty, orig_bid))
                    cur_clone = conn.execute(
                        "INSERT INTO user_blueprints "
                        "(hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes, cost_per_run) "
                        "VALUES (?,?,?,?,?,?,?,?,?)",
                        (brow[0], brow[1], brow[2], brow[3], brow[4], brow[5], rem_qty, brow[6], brow[7]),
                    )
                    clone_bid = int(cur_clone.lastrowid)
                    base_runs = max(1, int(src.get("runs") or 1))
                    ru_row = conn.execute(
                        "SELECT runs_used FROM plan_blueprint_bindings WHERE plan_id=? AND blueprint_id=?",
                        (plan_id, orig_bid),
                    ).fetchone()
                    ru_val = int(ru_row[0]) if ru_row and ru_row[0] is not None else base_runs
                    if orig_qty > 1 and ru_val > base_runs:
                        keep_ru = max(1, round(ru_val * keep_qty / orig_qty))
                        rem_ru = max(1, ru_val - keep_ru)
                        conn.execute(
                            "UPDATE plan_blueprint_bindings SET runs_used=? WHERE plan_id=? AND blueprint_id=?",
                            (keep_ru, plan_id, orig_bid),
                        )
                    else:
                        rem_ru = ru_val
                    conn.execute(
                        "INSERT OR REPLACE INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?,?,?)",
                        (rem_id, clone_bid, rem_ru),
                    )
                    moved = [clone_bid, *moved]
                    split_clone = (orig_bid, clone_bid, orig_qty)
                    conn.execute(
                        "UPDATE production_plans SET assigned_blueprint_id=? WHERE id=?",
                        (moved[0], rem_id),
                    )
            conn.execute(
                "UPDATE production_plans SET parallels=?, assigned_blueprint_id=? WHERE id=?",
                (lines, first_kept, plan_id),
            )
            move_bindings(conn, plan_id, rem_id, [b for b in moved if split_clone is None or b != split_clone[1]])
            conn.commit()
        except Exception:
            conn.rollback()
            log.exception("部分启动拆分失败 plan_id=%s", plan_id)
            return {
                "ok": False,
                "code": "split_failed",
                "message": t("拆分计划失败，见日志", "Failed to split the plan; see logs"),
                "started_lines": 0,
            }
    finally:
        conn.close()

    from services.industry import plan_service

    fresh = plan_service.load_plan(plan_id)
    if not fresh:
        _rollback_split(plan_id, rem_id, total, src, moved, split_clone=split_clone)
        return {
            "ok": False,
            "code": "no_id",
            "message": t("拆分后计划丢失", "Plan is missing after splitting"),
            "started_lines": 0,
        }

    try:
        res = start_plan(
            fresh,
            mat_hangar_id=mat_hangar_id,
            char_name=char_name,
            facility=facility,
            allow_short=allow_short,
            allow_bp_short=allow_bp_short,
            auto_bind=False,
        )
    except Exception:
        log.exception("部分启动失败 plan_id=%s", plan_id)
        res = {"ok": False, "code": "error", "message": t("启动失败，见日志", "Start failed; see logs")}

    if not res.get("ok"):
        _rollback_split(plan_id, rem_id, total, src, moved, split_clone=split_clone)
        out = dict(res)
        out["started_lines"] = 0
        out.setdefault("message", t("启动失败", "Start failed"))
        return out

    out = dict(res)
    out["started_lines"] = lines
    out["remainder_plan_id"] = rem_id
    detail = str(res.get("message") or "").strip("；")
    if is_english():
        out["message"] = f"Started {lines} line(s); {remainder_lines} remaining pending" + (
            f"; {detail}" if detail else ""
        )
    else:
        out["message"] = f"已启动 {lines} 条，剩余 {remainder_lines} 条待生产" + (f"；{detail}" if detail else "")
    return out


def start_plan_batch(
    plans: list[dict],
    *,
    mat_hangar_id: int | None,
    allow_short: bool = False,
    char_name: str | None = None,
    facility: str | None = None,
) -> dict:
    """批量启动（产线小助手/组）。逐条独立，单条失败不中断其余。"""
    results = []
    for plan in plans:
        res = start_plan(
            plan,
            mat_hangar_id=mat_hangar_id,
            allow_short=allow_short,
            char_name=char_name,
            facility=facility,
        )
        results.append({"plan": plan, **res})
    ok_count = sum(1 for r in results if r.get("ok"))
    return {"ok": ok_count == len(results), "ok_count": ok_count, "total": len(results), "results": results}
