"""生产计划完成：产出入库、绑定流程消耗、子项清理与审计回填。"""

from __future__ import annotations

from core.constants import PLAN_LOCKED_STATUSES, PLAN_TERMINAL_STATUSES
from core.logger import log
from services.industry.plan_bp_binding import (
    _binding_shortfall,
    _bp_available_runs,
    _clear_plan_bindings,
    _placeholders,
    blueprint_line_capacity,
    get_plan_blueprints,
    get_plan_runs_map,
)
from services.industry.plan_execution.research_output import (
    _deposit_research_output,
    _improve_bound_bpo_level,
    output_per_run,
)
from services.industry.plan_execution.runtime import _container, _now_str, _snapshot_total
from services.industry.plan_execution.subitems import (
    _load_plan_row,
    _no_other_active_mother,
    remove_completed_children,
    snapshot_subitem_costs,
)


def complete_plan(
    plan: dict,
    *,
    conn=None,
    actual_output_runs: int | None = None,
    actual_bpc_count: int | None = None,
    allow_bp_short: bool = False,
) -> dict:
    """ready/in_progress/running → completed：入库产出 + 消耗绑定 BPC。

    完整说明见 docs/dev/module-notes.md 的 services/plan_execution.py :: complete_plan 一节。
    """
    from services.infra.ui_text import is_english
    from services.infra.ui_text import text as t

    plan_id = plan.get("id")
    if not plan_id:
        return {"ok": False, "message": t("计划无 id", "Plan has no id"), "deposited": 0}
    from services.industry.plan_bp_binding import consume_bpc_runs
    from services.industry.plan_job_kinds import OUTPUT_BPC, OUTPUT_IMPROVED_BPO, is_science, output_kind
    from services.storage import inventory_manager

    own_conn = conn is None
    if own_conn:
        conn = _container().db.direct_connect("user")
    messages: list[str] = []
    deposited = 0
    removed = 0
    savepoint = f"sp_complete_{int(plan_id)}"

    def _reject(payload: dict) -> dict:
        conn.execute(f"RELEASE {savepoint}")
        return payload

    try:
        conn.execute(f"SAVEPOINT {savepoint}")
        row = conn.execute(
            "SELECT status, product_type_id, deposit_hangar_id, runs, parallels, material_cost, "
            "assigned_blueprint_id, material_cost_snapshot, activity, actual_output_runs, "
            "decryptor_type_id, group_number, sub_level, research_target_level "
            "FROM production_plans WHERE id=?",
            (plan_id,),
        ).fetchone()
        if row is None:
            return _reject(
                {"ok": False, "message": t("计划不存在或已完成", "Plan not found or already completed"), "deposited": 0}
            )
        (
            db_status,
            product_type_id,
            deposit_hangar_id,
            runs,
            parallels,
            mat_cost,
            assigned_bp,
            cost_snap,
            activity,
            actual_output_runs_db,
            decryptor_type_id,
            group_number,
            sub_level,
            target_level,
        ) = row
        if db_status in PLAN_TERMINAL_STATUSES:
            return _reject({"ok": True, "message": t("计划已完成", "Plan already completed"), "deposited": 0})
        if db_status not in PLAN_LOCKED_STATUSES:
            return _reject(
                {
                    "ok": False,
                    "code": "not_started",
                    "message": t(
                        "计划尚未启动（材料未扣减），请先启动再下线",
                        "Plan has not been started (materials not deducted); start it before completing",
                    ),
                    "deposited": 0,
                }
            )

        effective_actual = actual_output_runs if actual_output_runs is not None else actual_output_runs_db

        if is_science(activity) and activity == "invention" and effective_actual is None:
            return _reject(
                {
                    "ok": False,
                    "code": "need_outcome",
                    "message": t(
                        "发明作业需要先填写实际产出流程数（成功）或标记发明失败",
                        "Invention jobs require the actual output runs (on success) or marking the invention as failed first",
                    ),
                    "deposited": 0,
                }
            )

        plan_parallels = max(int(parallels or 1), 1)
        plan_runs = max(int(runs or 1), 1)
        bound_ids = get_plan_blueprints(plan_id, conn=conn)
        runs_map = get_plan_runs_map(conn, plan_id, plan_runs)
        if not bound_ids and assigned_bp:
            bound_ids = [assigned_bp]
        if bound_ids:
            short = _binding_shortfall(conn, bound_ids, plan_parallels, plan_runs, activity=activity, runs_map=runs_map)
            if short and not allow_bp_short and not is_science(activity):
                return _reject(
                    {
                        "ok": False,
                        "message": t(
                            f"蓝图绑定不满足完成条件：{short}。请先在蓝图列补绑蓝图后重试。",
                            f"Blueprint binding does not satisfy completion: {short}. Bind more blueprints in the Blueprint column and retry.",
                        ),
                        "deposited": 0,
                    }
                )
            if short:
                messages.append(
                    t(
                        f"⚠ 蓝图流程不足（{short}），已强制下线；请用全量剪贴板导入矫正账面",
                        f"⚠ Blueprint runs insufficient ({short}); forced completion. Fix the recorded counts with a full clipboard import",
                    )
                )
                log.warning("强制完成计划 %s：%s", plan_id, short)
        elif is_science(activity):
            return _reject(
                {
                    "ok": False,
                    "code": "need_blueprint",
                    "message": t(
                        "科研作业需要先绑定输入蓝图才能完成",
                        "Research jobs require a bound input blueprint before completion",
                    ),
                    "deposited": 0,
                }
            )

        bp_attempt_short: int | None = None
        if activity == "invention":
            need_attempts = plan_runs * plan_parallels
            available_attempts = sum(int(_bp_available_runs(conn, bid)) for bid in bound_ids)
            if need_attempts > available_attempts:
                if not allow_bp_short:
                    return _reject(
                        {
                            "ok": False,
                            "code": "blueprint_short",
                            "message": t(
                                (
                                    f"声明 {need_attempts} 次尝试，绑定 BPC 仅 {available_attempts} 流程；"
                                    "请补绑流程足够的 T1 蓝图拷贝，或显式强制完成（会记录流程缺口）"
                                ),
                                (
                                    f"Declared {need_attempts} attempts but bound BPCs have only {available_attempts} runs; "
                                    "bind T1 blueprint copies with enough runs, or force completion explicitly (the run gap is recorded)"
                                ),
                            ),
                            "deposited": 0,
                        }
                    )
                bp_attempt_short = need_attempts - available_attempts
                messages.append(
                    t(
                        f"⚠ 发明流程不足：声明 {need_attempts} 次尝试，绑定 BPC 仅 {available_attempts} 流程；"
                        f"缺口 {bp_attempt_short} 已记入审计列",
                        f"⚠ Invention runs insufficient: declared {need_attempts} attempts but bound BPCs have only "
                        f"{available_attempts} runs; gap {bp_attempt_short} recorded in the audit column",
                    )
                )
                log.warning("强制完成发明计划 %s：尝试缺口 %s", plan_id, bp_attempt_short)

        if actual_output_runs is not None and is_science(activity):
            conn.execute(
                "UPDATE production_plans SET actual_output_runs=? WHERE id=?",
                (int(actual_output_runs), plan_id),
            )

        now = _now_str()
        cur = conn.execute(
            "UPDATE production_plans SET status='completed', completed_at=?, deposited=0, "
            "assigned_blueprint_id=NULL, material_short='', deducted_materials='' "
            f"WHERE id=? AND status IN ({_placeholders(PLAN_LOCKED_STATUSES)})",
            (now, plan_id, *PLAN_LOCKED_STATUSES),
        )
        if cur.rowcount == 0:
            return _reject({"ok": True, "message": t("计划已完成", "Plan already completed"), "deposited": 0})

        kind = output_kind(activity)

        if kind == OUTPUT_BPC:
            deposited = _deposit_research_output(
                conn,
                plan_id=plan_id,
                activity=activity,
                product_type_id=product_type_id,
                deposit_hangar_id=deposit_hangar_id,
                runs=plan_runs,
                parallels=plan_parallels,
                actual_output_runs=effective_actual,
                actual_bpc_count=actual_bpc_count,
                decryptor_type_id=decryptor_type_id,
                messages=messages,
            )
        elif kind == OUTPUT_IMPROVED_BPO:
            deposited = _improve_bound_bpo_level(
                conn,
                plan_id=plan_id,
                activity=activity,
                target_level=int(target_level or 0),
                messages=messages,
            )
        elif deposit_hangar_id and deposit_hangar_id > 0 and product_type_id:
            total_mult = max(int(runs or 1), 1) * max(int(parallels or 1), 1)
            total_qty = total_mult * output_per_run(product_type_id, activity=activity)
            snap_total = _snapshot_total(cost_snap)
            base_mat_cost = snap_total if snap_total is not None else (mat_cost or 0)
            # W13: 补齐安装费与所耗 BPC 单流程成本
            extra_cost = 0.0
            try:
                fee_row = conn.execute(
                    "SELECT COALESCE(installation_fee, 0) FROM production_plans WHERE id=?",
                    (plan_id,),
                ).fetchone()
                if fee_row and fee_row[0]:
                    extra_cost += float(fee_row[0])
            except Exception:
                log.debug("services/plan_execution.py:1134 suppressed exception", exc_info=True)
            if bound_ids:
                try:
                    bpc_rows = conn.execute(
                        f"SELECT id, is_bpo, COALESCE(cost_per_run, 0), COALESCE(quantity, 1) FROM user_blueprints "
                        f"WHERE id IN ({','.join('?' for _ in bound_ids)})",
                        bound_ids,
                    ).fetchall()
                    # 按每张绑定蓝图实际覆盖产线折算（BPO 产线计 0，不把 BPC 单次成本摊到 BPO 产线）
                    cost_lines_left = max(1, int(plan_parallels or 1))
                    row_by_id = {int(r[0]): r for r in bpc_rows}
                    weighted_bpc_cost = 0.0
                    for bid in bound_ids:
                        if cost_lines_left <= 0:
                            break
                        brow = row_by_id.get(int(bid))
                        if not brow:
                            continue
                        cap = min(cost_lines_left, blueprint_line_capacity(brow[3]))
                        if cap <= 0:
                            continue
                        cost_lines_left -= cap
                        if not brow[1] and float(brow[2] or 0) > 0:
                            raw_used = max(1, int(runs_map.get(int(bid), plan_runs)) if bid in runs_map else plan_runs)
                            stack_runs = raw_used if (cap > 1 and raw_used > plan_runs) else raw_used * cap
                            weighted_bpc_cost += float(brow[2]) * stack_runs
                    extra_cost += weighted_bpc_cost
                except Exception:
                    log.debug("services/plan_execution.py:1146 suppressed exception", exc_info=True)
            cost_basis = base_mat_cost + extra_cost
            cost_price = cost_basis / max(total_qty, 1)
            from services.market.financial_cost_bridge import is_esi_bound_hangar, record_local_plan_cost_lot

            inst_fee_val = 0.0
            try:
                fee_check = conn.execute(
                    "SELECT COALESCE(installation_fee, 0) FROM production_plans WHERE id=?",
                    (plan_id,),
                ).fetchone()
                inst_fee_val = float(fee_check[0] or 0.0) if fee_check else 0.0
            except Exception:
                log.debug("读取计划安装费失败 plan_id=%s", plan_id, exc_info=True)
            if cost_price > 0:
                record_local_plan_cost_lot(
                    conn,
                    plan_id=int(plan_id),
                    product_type_id=int(product_type_id),
                    quantity=float(total_qty),
                    unit_cost=round(cost_price, 2),
                    installation_fee=inst_fee_val,
                )
            if is_esi_bound_hangar(deposit_hangar_id):
                deposited = 1
                messages.append(
                    t(
                        "产出机库已绑定 ESI，已将成品成本写入财务账本，数量将由 ESI 同步刷新",
                        "Output hangar is ESI-bound; unit cost recorded to ledger, stock will refresh via ESI sync",
                    )
                )
            else:
                inventory_manager.add_item(
                    deposit_hangar_id, product_type_id, total_qty, round(cost_price, 2), conn=conn
                )
                deposited = 1
                messages.append(t(f"成品 {total_qty} 件已入库", f"{total_qty} units deposited into stock"))
            if not cost_basis:
                source = t("启动快照", "startup snapshot") if snap_total is not None else "material_cost"
                messages.append(
                    t(
                        f"⚠ {source} 成本为 0（可能未成功估值），入库成本价为 0",
                        f"⚠ {source} cost is 0 (valuation may have failed); deposited unit cost is 0",
                    )
                )
        else:
            messages.append(t("未设置产出机库，跳过入库", "No output hangar set; skipped depositing"))

        if kind == OUTPUT_BPC and activity == "invention":
            need_left = plan_runs * plan_parallels
            clean_bids = [int(b) for b in bound_ids if int(b) > 0]
            bpo_map: dict[int, bool] = {}
            if clean_bids:
                ph = ",".join("?" for _ in clean_bids)
                for r_bid, r_bpo in conn.execute(
                    f"SELECT id, is_bpo FROM user_blueprints WHERE id IN ({ph})",
                    clean_bids,
                ).fetchall():
                    bpo_map[int(r_bid)] = bool(r_bpo)
            for bid in bound_ids:
                is_bpo = bpo_map.get(int(bid))
                if is_bpo is None or is_bpo:
                    continue
                take = min(need_left, int(_bp_available_runs(conn, bid)))
                if take <= 0:
                    continue
                need_left -= take
                res = consume_bpc_runs(conn, bid, take)
                if res.get("skipped"):
                    continue
                if res.get("deleted"):
                    messages.append(t("输入蓝图已耗尽并移除", "Input blueprint exhausted and removed"))
                else:
                    messages.append(
                        t(
                            f"输入蓝图剩余 {res.get('new_quantity')}×{res.get('new_runs')} 流程",
                            f"Input blueprint remaining: {res.get('new_quantity')}×{res.get('new_runs')} runs",
                        )
                    )
            if need_left > 0:
                messages.append(
                    t(
                        f"⚠ 输入流程仅够 {plan_runs * plan_parallels - need_left} 次尝试，缺口 {need_left} 已记审计列",
                        f"⚠ Input runs cover only {plan_runs * plan_parallels - need_left} attempts; "
                        f"gap {need_left} recorded in the audit column",
                    )
                )
        elif not is_science(activity):
            lines_left = plan_parallels
            clean_bids = [int(b) for b in bound_ids if int(b) > 0]
            bp_info_map: dict[int, tuple[bool, int]] = {}
            if clean_bids:
                ph = ",".join("?" for _ in clean_bids)
                for r_bid, r_bpo, r_qty in conn.execute(
                    f"SELECT id, is_bpo, quantity FROM user_blueprints WHERE id IN ({ph})",
                    clean_bids,
                ).fetchall():
                    bp_info_map[int(r_bid)] = (bool(r_bpo), int(r_qty or 1))
            for bid in bound_ids:
                if lines_left <= 0:
                    break
                brow = bp_info_map.get(int(bid))
                if not brow:
                    continue
                if brow[0]:
                    lines_left -= blueprint_line_capacity(brow[1])
                    messages.append(t("BPO 可无限次使用，跳过消耗", "BPO is reusable; skipping consumption"))
                    continue
                cover = min(lines_left, blueprint_line_capacity(brow[1]))
                if cover <= 0:
                    continue
                lines_left -= cover
                raw_used = max(1, int(runs_map[bid]) if bid in runs_map else plan_runs)
                use_runs = raw_used if (cover > 1 and raw_used > plan_runs) else raw_used * cover
                res = consume_bpc_runs(conn, bid, use_runs)
                if res.get("skipped"):
                    continue
                if res.get("deleted"):
                    messages.append(t("绑定蓝图已耗尽并移除", "Bound blueprint exhausted and removed"))
                else:
                    messages.append(
                        t(
                            f"绑定蓝图剩余 {res.get('new_quantity')}×{res.get('new_runs')} 流程",
                            f"Bound blueprint remaining: {res.get('new_quantity')}×{res.get('new_runs')} runs",
                        )
                    )
        else:
            messages.append(t("科研作业不消耗输入蓝图流程", "Research jobs do not consume input blueprint runs"))

        _clear_plan_bindings(conn, plan_id)

        if deposited:
            conn.execute("UPDATE production_plans SET deposited=? WHERE id=?", (deposited, plan_id))

        if (
            int(sub_level or 0) == 0
            and int(group_number or 0) > 0
            and _no_other_active_mother(conn, plan_id, int(group_number))
        ):
            removed = remove_completed_children(int(group_number), conn=conn)
            if removed:
                messages.append(
                    t(
                        f"已清理 {removed} 条已完成的子项产线",
                        f"Removed {removed} completed child plan lines",
                    )
                )

        if bp_attempt_short is not None:
            conn.execute(
                "UPDATE production_plans SET bp_attempt_short=? WHERE id=?",
                (bp_attempt_short, plan_id),
            )

        conn.execute(f"RELEASE {savepoint}")
        if own_conn:
            conn.commit()
    except Exception:
        log.exception("完成计划 %s 失败", plan_id)
        try:
            conn.execute(f"ROLLBACK TO {savepoint}")
            conn.execute(f"RELEASE {savepoint}")
        except Exception:
            log.exception("完成计划 %s 回滚 SAVEPOINT 失败", plan_id)
        if own_conn:
            conn.rollback()
        return {
            "ok": False,
            "code": "complete_failed",
            "message": t("完成失败，已回滚（详见日志）", "Completion failed and was rolled back (see logs)"),
            "deposited": 0,
        }
    finally:
        if own_conn:
            conn.close()

    if own_conn and int(sub_level or 0) > 0:
        child_row = _load_plan_row(plan_id)
        if child_row is not None:
            snapshot_subitem_costs([child_row])

    return {
        "ok": True,
        "message": ("; " if is_english() else "；").join(messages),
        "deposited": deposited,
        "removed": removed,
    }
