"""生产计划撤销与重置复用：材料返还、状态回退与已完成后重置。"""

from __future__ import annotations

import json

from core.constants import PLAN_LOCKED_STATUSES, PLAN_TERMINAL_STATUSES
from core.logger import log
from services.industry.plan_bp_binding import _clear_plan_bindings, _placeholders
from services.industry.plan_execution.runtime import _container, parse_cost_snapshot


def cancel_plan(plan: dict) -> dict:
    """撤销启动：in_progress → pending，并返还已扣减材料到材料机库。

    以 DB 权威值为准（调用方传入的 plan dict 可能是启动前的旧值）：
    返还机库取 production_plans.mat_hangar_id（start_plan 已持久化生效机库）；
    返还数量 = start_plan 持久化的 deducted_materials 快照（精确还原），
    旧计划无快照时回退「需求 − 缺口」（material_short）推导。
    返还**成本**优先取 material_cost_snapshot 的启动单价（与扣减时一致）；
    无快照时回退机库现有单位成本（避免加权平均成本被稀释）。
    返还 + 状态重置在同一事务内完成，失败整体回滚（避免重复撤销重复返还）。

    Returns: {"ok": bool, "message": str, "returned": int, "returned_list": list[dict]}
    """
    from services.industry.plan_start_gate import material_requirements
    from services.infra.ui_text import is_english
    from services.infra.ui_text import text as t
    from services.storage import inventory_manager

    plan_id = plan.get("id")
    if not plan_id:
        return {"ok": False, "message": t("计划无 id", "Plan has no id"), "returned": 0, "returned_list": []}

    returned_list: list[dict] = []
    cost_map: dict[int, float] = {}
    with _container().db.connect("user") as conn:
        row = conn.execute(
            "SELECT status, mat_hangar_id, material_short, deducted_materials, material_cost_snapshot, "
            "product_type_id, runs, parallels, me_level, te_level, activity, solar_system_id, facility "
            "FROM production_plans WHERE id=?",
            (plan_id,),
        ).fetchone()
        if row is None:
            return {"ok": False, "message": t("计划不存在", "Plan not found"), "returned": 0, "returned_list": []}
        (
            db_status,
            mat_hangar_id,
            material_short,
            deducted_materials,
            cost_snap,
            db_prod_tid,
            db_runs,
            db_parallels,
            db_me,
            db_te,
            db_activity,
            db_solar,
            db_facility,
        ) = row
        if db_status not in PLAN_LOCKED_STATUSES:
            return {
                "ok": False,
                "message": t("仅生产中或待下线计划可撤销", "Only in-progress or ready plans can be undone"),
                "returned": 0,
                "returned_list": [],
            }

        if mat_hangar_id:
            snap_unit = parse_cost_snapshot(cost_snap).get("unit") or {}
            current_cost_map = inventory_manager.get_hangar_cost_map(mat_hangar_id)
            cost_map = {**current_cost_map, **snap_unit} if snap_unit else current_cost_map
            snapshot: dict[int, int] = {}
            has_valid_snapshot = False
            raw_snapshot = deducted_materials or ""
            if raw_snapshot:
                try:
                    parsed_snap = json.loads(raw_snapshot)
                    if isinstance(parsed_snap, dict):
                        snapshot = {int(k): int(v) for k, v in parsed_snap.items()}
                        has_valid_snapshot = True
                except (TypeError, ValueError):
                    log.warning("计划 %s 的 deducted_materials 快照无法解析，回退推导口径", plan_id)
                    snapshot = {}
            if has_valid_snapshot:
                try:
                    from services.infra.name_resolver import resolve_item_names_batch

                    with _container().db.connect("ref") as ref_conn:
                        names = resolve_item_names_batch(ref_conn, list(snapshot.keys()))
                except Exception:
                    log.warning("撤销计划 %s：材料名称解析失败，返还列表名称留空", plan_id, exc_info=True)
                    names = {}
                for tid, deducted in snapshot.items():
                    if deducted > 0:
                        returned_list.append({"type_id": tid, "name": names.get(tid, ""), "qty": deducted})
            else:
                auth_plan = dict(plan)
                auth_plan.update(
                    {
                        "id": plan_id,
                        "product_type_id": db_prod_tid,
                        "runs": db_runs,
                        "parallels": db_parallels,
                        "me_level": db_me,
                        "te_level": db_te,
                        "activity": db_activity,
                        "solar_system_id": db_solar,
                        "facility": db_facility,
                        "mat_hangar_id": mat_hangar_id,
                    }
                )
                reqs = material_requirements(auth_plan)
                short: dict[int, int] = {}
                raw = material_short or ""
                if raw:
                    try:
                        short = {int(k): int(v) for k, v in json.loads(raw).items()}
                    except (TypeError, ValueError):
                        log.warning("计划 %s 的 material_short 无法解析，按无缺口推导返还量", plan_id)
                        short = {}
                for r in reqs:
                    tid = int(r["type_id"])
                    missing = short.get(tid, 0)
                    deducted = max(0, int(r["need"]) - missing)
                    if deducted > 0:
                        returned_list.append({"type_id": tid, "name": r.get("name", ""), "qty": deducted})

        cur = conn.execute(
            "UPDATE production_plans SET status='pending', started_at=NULL, material_short='', "
            "deducted_materials='', material_cost_snapshot='', assigned_blueprint_id=NULL "
            f"WHERE id=? AND status IN ({_placeholders(PLAN_LOCKED_STATUSES)})",
            (plan_id, *PLAN_LOCKED_STATUSES),
        )
        if cur.rowcount == 0:
            return {
                "ok": False,
                "message": t("仅生产中或待下线计划可撤销", "Only in-progress or ready plans can be undone"),
                "returned": 0,
                "returned_list": [],
            }

        from services.market.financial_cost_bridge import is_esi_bound_hangar

        mat_esi_bound = is_esi_bound_hangar(mat_hangar_id)
        if not mat_esi_bound:
            for r in returned_list:
                inventory_manager.add_item(
                    mat_hangar_id, r["type_id"], r["qty"], cost_map.get(r["type_id"], 0), conn=conn
                )
        else:
            returned_list = []
        _clear_plan_bindings(conn, plan_id)

    returned_total = sum(r["qty"] for r in returned_list)
    if is_english():
        msg = "Start undone"
        if mat_esi_bound:
            msg += " (material hangar is ESI-bound; manual return skipped)"
        elif returned_total:
            msg += f"; returned {returned_total} materials"
        elif not mat_hangar_id:
            msg += " (no material hangar set; nothing returned)"
    else:
        msg = "已撤销启动"
        if mat_esi_bound:
            msg += "（材料机库已绑定 ESI，跳过手工返还）"
        elif returned_total:
            msg += f"，返还 {returned_total} 件材料"
        elif not mat_hangar_id:
            msg += "（未设置材料机库，无材料返还）"
    return {"ok": True, "message": msg, "returned": returned_total, "returned_list": returned_list}


def reset_plan_for_reuse(plan_id: int) -> dict:
    """设为待生产：仅 completed 计划复用（不返还材料——材料已变为成品）。

    清除 started_at / completed_at / deposited / material_short / 启动成本快照与蓝图占用、
    以及**发明实际产出回填**（`actual_output_runs`）—— 不清它，「待下线」判定
    （`_is_pending_invention` 靠它是否为 NULL）会认为已回填过，复用的第二轮不再弹回填窗，
    产出/成本还会沿用上一轮的旧值。
    `bp_attempt_short`（上一轮强制完成的流程缺口审计）也一并清空，否则复用后会被当成
    「本轮缺口」展示。
    置回 pending 供再次启动。不触碰库存（成品已入库、材料不退回）。
    快照必须清掉：否则「复用后未重新启动就再次下线」会误用上一轮的启动成本。

    Returns: {"ok": bool, "message": str}
    """
    from services.infra.ui_text import text as t

    if not plan_id:
        return {"ok": False, "message": t("计划无 id", "Plan has no id")}
    with _container().db.connect("user") as conn:
        row = conn.execute("SELECT status FROM production_plans WHERE id=?", (plan_id,)).fetchone()
        if row is None:
            return {"ok": False, "message": t("计划不存在", "Plan not found")}
        if row[0] not in PLAN_TERMINAL_STATUSES:
            return {
                "ok": False,
                "message": t("仅已完成计划可设为待生产", "Only completed plans can be reset to pending"),
            }
        conn.execute(
            "UPDATE production_plans SET status='pending', started_at=NULL, completed_at=NULL, "
            "deposited=0, material_short='', deducted_materials='', material_cost_snapshot='', "
            "actual_output_runs=NULL, bp_attempt_short=NULL, "
            "assigned_blueprint_id=NULL WHERE id=?",
            (plan_id,),
        )
        _clear_plan_bindings(conn, plan_id)
    return {"ok": True, "message": t("已重置为待生产", "Reset to pending")}
