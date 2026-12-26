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
    bind_blueprints,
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
    from services.storage import inventory_manager

    plan_id = plan.get("id")
    if not plan_id:
        return {"ok": False, "code": "no_id", "message": "计划无 id", "shortfalls": [], "plan_id": None}

    status = _plan_status(plan_id)
    if status != PLAN_STATUS_PENDING:
        code, message = _START_STATUS_REJECTIONS.get(status, ("no_id", "计划不存在"))
        return {"ok": False, "code": code, "message": message, "shortfalls": [], "plan_id": plan_id}

    if not mat_hangar_id or int(mat_hangar_id) <= 0:
        return {
            "ok": False,
            "code": "material_hangar_missing",
            "message": _MATERIAL_HANGAR_MISSING,
            "shortfalls": [],
            "plan_id": plan_id,
        }

    if not allow_short:
        with _container().db.connect("user") as gate_conn:
            if _has_pending_children(gate_conn, plan):
                return {
                    "ok": False,
                    "code": "children_pending",
                    "message": "该计划还有未完成的下级子项产线，请先完成下级子项后再启动",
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
            "message": "材料需求计算失败，已阻止启动（详见日志）",
            "shortfalls": [],
            "plan_id": plan_id,
        }
    shortfalls = [r for r in reqs if (r.get("missing") or 0) > 0]
    if shortfalls and not allow_short:
        return {
            "ok": False,
            "code": "material_short",
            "message": f"材料不足 {len(shortfalls)} 种",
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
            bind_blueprints(plan_id, picks)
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
                "message": "未绑定输入蓝图：拷贝/研究必须指定一张蓝图原本（BPO）"
                if unbound_rule == RULE_BPO_ONLY
                else "未绑定输入蓝图：发明必须指定一张流程足够的蓝图拷贝（BPC）",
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
            bp_short_warn = f"⚠ 蓝图流程不足（{short}），已强制启动；账面流程数请用全量剪贴板导入矫正"
            log.warning("强制启动计划 %s：%s", plan_id, short)
        assigned_bp = bound_ids[0]
    elif plan_parallels > 1 and not allow_bp_short:
        return {
            "ok": False,
            "code": "blueprint_short",
            "message": f"请先在蓝图列绑定 {plan_parallels} 张蓝图（并行 {plan_parallels} 条产线各需一张）",
            "shortfalls": [],
            "plan_id": plan_id,
        }

    now = _now_str()
    new_solar = inventory_manager.get_hangar_system_id(mat_hangar_id) if mat_hangar_id else None
    unit_costs = inventory_manager.get_hangar_cost_map(mat_hangar_id) if mat_hangar_id else {}
    deducted_json = ""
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
                return {"ok": False, "code": "no_id", "message": "计划不存在", "shortfalls": [], "plan_id": plan_id}
            status = str(row[0] or "").lower()
            if status == PLAN_STATUS_PENDING:
                log.warning("计划 %s 残留启动扣料快照，拒绝再次启动（防覆盖快照）", plan_id)
                return {
                    "ok": False,
                    "code": "snapshot_exists",
                    "message": "计划残留上次启动的扣料快照，请先撤销启动或重置计划后再试",
                    "shortfalls": [],
                    "plan_id": plan_id,
                }
            code, message = _START_STATUS_REJECTIONS.get(status, ("no_id", "计划不存在"))
            return {"ok": False, "code": code, "message": message, "shortfalls": [], "plan_id": plan_id}

        if mat_hangar_id:
            deducted_snapshot: dict[str, int] = {}
            cost_total = 0.0
            for r in reqs:
                deducted = inventory_manager.deduct_item(mat_hangar_id, r["type_id"], r["need"], conn=conn)
                if deducted > 0:
                    deducted_snapshot[str(r["type_id"])] = deducted
                    cost_total += float(unit_costs.get(int(r["type_id"]), 0.0)) * deducted
            deducted_json = json.dumps(deducted_snapshot, ensure_ascii=False)
            cost_snapshot_json = json.dumps(
                {
                    "total": round(cost_total, 2),
                    "unit": {k: round(float(unit_costs.get(int(k), 0.0)), 4) for k in deducted_snapshot},
                },
                ensure_ascii=False,
            )
            conn.execute(
                "UPDATE production_plans SET deducted_materials=?, material_cost_snapshot=? WHERE id=?",
                (deducted_json, cost_snapshot_json, plan_id),
            )

    message = "计划已启动"
    if shortfalls:
        message += f"，材料缺口 {len(shortfalls)} 种已标记待补"
    if auto_bound:
        message += "，已自动绑定蓝图"
    if bp_short_warn:
        message += f"\n{bp_short_warn}"
    return {"ok": True, "code": "ok", "message": message, "shortfalls": shortfalls, "plan_id": plan_id}


def _rollback_split(plan_id: int, rem_id: int, total: int, src: dict, moved: list[int]) -> None:
    """部分启动失败 → 把拆出的两行并回一条（**单事务**）。

    只在原行仍是 pending 时才动：`start_plan` 若已生效（正常路径不会），
    抹掉状态会丢真实数据。回滚只涉及绑定表 plan_id / 余量行 / parallels 三处 ——
    `started_at`、`deducted_materials` 等在失败路径上根本没被写过。
    """
    if not rem_id:
        return
    conn = _container().db.direct_connect("user")
    try:
        try:
            move_bindings(conn, rem_id, plan_id, moved)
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
    src = repo.get_by_id(plan_id)
    if not src:
        return {"ok": False, "code": "no_id", "message": "计划不存在", "started_lines": 0}
    total = max(int(src.get("parallels") or 1), 1)
    status = str(src.get("status") or "").lower()
    if status != "pending":
        return {"ok": False, "code": "not_pending", "message": "只有待生产计划可以部分启动", "started_lines": 0}
    try:
        lines = int(lines)
    except (TypeError, ValueError):
        lines = 0
    if not 1 <= lines < total:
        return {"ok": False, "code": "bad_lines", "message": f"启动条数需在 1..{total - 1} 之间", "started_lines": 0}

    gate = _container().db.direct_connect("user")
    try:
        if _has_pending_children(gate, src):
            return {
                "ok": False,
                "code": "children_pending",
                "message": "该计划还有未完成的下级子项产线，请先完成下级子项后再启动",
                "started_lines": 0,
            }
    finally:
        gate.close()

    if not mat_hangar_id or int(mat_hangar_id) <= 0:
        return {
            "ok": False,
            "code": "material_hangar_missing",
            "message": _MATERIAL_HANGAR_MISSING,
            "started_lines": 0,
        }

    bound = list(get_plan_binding_state(plan_id).get("bound") or [])
    remainder_lines = total - lines

    conn = _container().db.direct_connect("user")
    try:
        existing = existing_blueprint_ids(conn, bound)
        keep = [b for b in bound if b in existing][:lines]
        keep_set = set(keep)
        moved = [b for b in bound if b not in keep_set]
        first_kept = keep[0] if keep else src.get("assigned_blueprint_id")
        try:
            conn.execute(
                "UPDATE production_plans SET parallels=?, assigned_blueprint_id=? WHERE id=?",
                (lines, first_kept, plan_id),
            )
            rem_id = repo.insert_split_remainder(
                plan_id,
                parallels=remainder_lines,
                assigned_blueprint_id=(moved[0] if moved else None),
                conn=conn,
            )
            move_bindings(conn, plan_id, rem_id, moved)
            conn.commit()
        except Exception:
            conn.rollback()
            log.exception("部分启动拆分失败 plan_id=%s", plan_id)
            return {"ok": False, "code": "split_failed", "message": "拆分计划失败，见日志", "started_lines": 0}
    finally:
        conn.close()

    from services.industry import plan_service

    fresh = plan_service.load_plan(plan_id)
    if not fresh:
        _rollback_split(plan_id, rem_id, total, src, moved)
        return {"ok": False, "code": "no_id", "message": "拆分后计划丢失", "started_lines": 0}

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
        res = {"ok": False, "code": "error", "message": "启动失败，见日志"}

    if not res.get("ok"):
        _rollback_split(plan_id, rem_id, total, src, moved)
        out = dict(res)
        out["started_lines"] = 0
        out.setdefault("message", "启动失败")
        return out

    out = dict(res)
    out["started_lines"] = lines
    out["remainder_plan_id"] = rem_id
    detail = str(res.get("message") or "").strip("；")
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
