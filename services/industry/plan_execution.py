"""
生产计划执行 — 倒计时 / 材料校验扣减 / 蓝图绑定占用消耗 / 完成入库

把「生产计划」从静态排产升级为可执行产线追踪：
  pending ──启动──▶ in_progress ──倒计时到期──▶ ready ──完成──▶ completed
  本模块只做纯逻辑与参数化 SQL，不依赖任何 UI；DB 经 get_container().db 访问。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from core.constants import (
    PLAN_LOCKED_STATUSES,
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    PLAN_TERMINAL_STATUSES,
)
from core.logger import log
from services.industry.plan_bp_binding import (
    _auto_bind_blueprints,
    _available_blueprint_options,  # noqa: F401
    _binding_hangar_mismatch,  # noqa: F401
    _binding_line_capacity,  # noqa: F401
    _binding_shortfall,
    _blueprint_capable,  # noqa: F401
    _blueprint_kind_violation,
    _bp_available_runs,
    _bp_per_copy_runs,  # noqa: F401
    _clear_plan_bindings,
    _load_plan_binding_context,  # noqa: F401
    _occupied_ids,  # noqa: F401
    _placeholders,
    _plan_activity,
    _split_bpc_consumption,  # noqa: F401
    bind_blueprint,  # noqa: F401
    bind_blueprints,
    bind_blueprints_many,  # noqa: F401
    binding_line_need,  # noqa: F401
    binding_shortfall,  # noqa: F401
    blueprint_line_capacity,
    consume_bpc_runs,
    ensure_plan_auto_bind,  # noqa: F401
    existing_blueprint_ids,
    find_available_blueprints,  # noqa: F401
    get_occupied_blueprint_ids,  # noqa: F401
    get_plan_binding_state,
    get_plan_blueprints,
    get_plan_runs_map,
    get_running_occupied_blueprint_ids,  # noqa: F401
    misplaced_bound_blueprints,  # noqa: F401
    move_bindings,
    plan_blueprint_ready,  # noqa: F401
    release_blueprint,  # noqa: F401
    resync_plan_bindings,  # noqa: F401
)
from services.industry.plan_start_gate import (
    _MATERIAL_HANGAR_MISSING,
    _START_STATUS_REJECTIONS,
    MaterialRequirementError,
    _active_plans_for_material_check,
    _has_pending_children,
    _pending_children_output_by_type,  # noqa: F401
    _plan_status,
    aggregate_material_requirements,  # noqa: F401
    check_materials,
    deduct_materials,  # noqa: F401
    get_plans_for_mat_hangar,  # noqa: F401
    material_requirements,
    preview_partial_start,  # noqa: F401
)
from services.storage.blueprint_reader import get_blueprint_products

_TIME_FMT = "%Y-%m-%d %H:%M:%S"


def _container():
    from core.container import get_container

    return get_container()


def parse_cost_snapshot(raw: str | None) -> dict:
    """解析 `material_cost_snapshot` JSON → ``{"total": float | None, "unit": {type_id: 单价}}``。

    启动时写入的格式：
    ``{"total": <启动时材料总成本>, "unit": {"<type_id>": <扣减时加权平均单价>}}``。

    空串 / 非 JSON / 结构异常 → 返回 ``{}``，调用方据此回退旧口径 ——
    快照损坏不应阻断完成或撤销。
    """
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        log.warning("成本快照 JSON 解析失败，本次回退旧口径")
        return {}
    if not isinstance(data, dict):
        return {}
    unit: dict[int, float] = {}
    for k, v in (data.get("unit") or {}).items():
        try:
            unit[int(k)] = float(v)
        except (TypeError, ValueError):
            continue
    total = data.get("total")
    return {"total": float(total) if isinstance(total, int | float) else None, "unit": unit}


def _snapshot_total(raw: str | None) -> float | None:
    """快照里的材料总成本；无快照返回 None（调用方回退 material_cost）。"""
    return parse_cost_snapshot(raw).get("total")


def _now_str() -> str:
    return datetime.now(UTC).strftime(_TIME_FMT)


def remaining_seconds(plan: dict, *, now: datetime | None = None) -> int | None:
    """倒计时剩余秒数。非进行中 / 无 started_at / 无时长 → None；已超时返回负值。

    now 可注入便于测试；started_at 以 naive UTC 解析（存储格式 "%Y-%m-%d %H:%M:%S"）。
    """
    if plan.get("status") not in PLAN_RUNNING_STATUSES:
        return None
    started = plan.get("started_at")
    duration = float(plan.get("calculated_time") or 0)
    if not started or duration <= 0:
        return None
    try:
        started_dt = datetime.strptime(started, _TIME_FMT)
    except (ValueError, TypeError):
        return None
    now_dt = now or datetime.now(UTC)
    if now_dt.tzinfo is not None:
        now_dt = now_dt.replace(tzinfo=None)
    return int((started_dt + timedelta(seconds=duration) - now_dt).total_seconds())


def expire_overdue_plans(db=None) -> int:
    """把已超时的进行中计划置为 ready（重启补算）。返回受影响行数。

    db: 可选注入的 DatabaseManager（便于测试）；None 时用 get_container().db。
    """
    db_mgr = db or _container().db
    now = datetime.now(UTC).replace(tzinfo=None)
    overdue: list[int] = []
    with db_mgr.connect("user") as conn:
        rows = conn.execute(
            "SELECT id, started_at, calculated_time FROM production_plans "
            f"WHERE status IN ({_placeholders(PLAN_RUNNING_STATUSES)}) AND started_at IS NOT NULL",
            PLAN_RUNNING_STATUSES,
        ).fetchall()
        for pid, started, dur in rows:
            try:
                started_dt = datetime.strptime(started, _TIME_FMT)
            except (ValueError, TypeError):
                continue
            if not dur or float(dur) <= 0:
                continue
            if (started_dt + timedelta(seconds=float(dur))) <= now:
                overdue.append(pid)
        updated = 0
        if overdue:
            ph = ",".join("?" for _ in overdue)
            cur = conn.execute(
                f"UPDATE production_plans SET status='ready' WHERE id IN ({ph}) "
                f"AND status IN ({_placeholders(PLAN_RUNNING_STATUSES)})",
                [*overdue, *PLAN_RUNNING_STATUSES],
            )
            updated = cur.rowcount
    return updated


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


def _expected_bpc_cost_per_run(product_type_id: int) -> float:
    """T2 发明产出的**期望单流程成本**（ISK/流程）；算不出 → 0（不写库）。

    复用 `services.industry.research_plans.research_cost_per_run`（与机库「自动填写每流程成本」
    同一口径）：取**命中该产物蓝图**的 outcome，而不是「最便宜的产物」。
    """
    from services.industry.research_plans import research_cost_per_run

    try:
        info = research_cost_per_run(_container().db, int(product_type_id))
    except Exception:
        log.exception("计算发明 BPC 单流程成本失败 bp=%s", product_type_id)
        return 0.0
    if not info or info.get("kind") != "invention":
        return 0.0
    outcomes = info.get("outcomes") or []
    matched = next((o for o in outcomes if int(o.get("blueprint_type_id") or 0) == int(product_type_id)), None)
    value = float((matched or {}).get("cost_per_run") or 0.0)
    if value <= 0:
        value = float(info.get("cost_per_run") or 0.0)
    return max(0.0, value)


def _deposit_research_output(
    conn,
    *,
    plan_id: int,
    activity: str,
    product_type_id: int | None,
    deposit_hangar_id: int | None,
    runs: int,
    parallels: int,
    actual_output_runs: int | None,
    actual_bpc_count: int | None = None,
    decryptor_type_id: int | None,
    messages: list[str],
) -> int:
    """把科研作业的产出（BPC）写入 user_blueprints。返回 1=有入库，0=跳过。

    - 拷贝：产出 parallels 份 BPC，每份 runs 流程；ME/TE 继承输入原图（游戏口径）。
    - 发明：产出 **成功产线数** 份 T2 BPC，每份流程数 = `actual_output_runs ÷ 张数`
      （NULL=未回填不写；0=失败不产出），ME/TE 由解码器决定（见 domain.research）。

    同机库 + 同蓝图 + 同 ME/TE + 同 runs 的已有 BPC → 累加 quantity，不新增行。
    发明产出的 T2 BPC 同时记录期望单流程成本（`cost_per_run`，制造评分按它计入利润）。
    """
    from domain.research import get_decryptor, invention_output_me_te
    from services.storage import inventory_manager

    if not product_type_id:
        messages.append("计划无产物 type_id，跳过产出蓝图入库")
        return 0
    if not deposit_hangar_id or deposit_hangar_id <= 0:
        messages.append("未设置产出机库，跳过产出蓝图入库")
        return 0

    if activity == "invention":
        if actual_output_runs is None:
            messages.append("发明未回填实际产出，跳过入库")
            return 0
        if actual_output_runs <= 0:
            messages.append("发明失败，无产出蓝图入库")
            return 0
        out_qty = max(1, int(actual_bpc_count or 1))
        out_runs = max(1, int(actual_output_runs) // out_qty)
        me, te = invention_output_me_te(get_decryptor(decryptor_type_id))
    else:
        out_runs = max(1, int(runs))
        me, te = _input_blueprint_me_te(conn, plan_id)
        out_qty = max(1, int(parallels))

    cost_per_run = _expected_bpc_cost_per_run(int(product_type_id)) if activity == "invention" else 0.0

    existing = conn.execute(
        "SELECT id, quantity, COALESCE(cost_per_run, 0) FROM user_blueprints "
        "WHERE hangar_id=? AND blueprint_type_id=? AND is_bpo=0 AND me_level=? AND te_level=? "
        "AND runs=? AND COALESCE(notes,'')='' LIMIT 1",
        (deposit_hangar_id, product_type_id, me, te, out_runs),
    ).fetchone()
    specs = f"{out_qty} 份 × {out_runs} 流程，ME{me}/TE{te}"
    if existing:
        old_id = int(existing[0])
        old_qty = int(existing[1] or 0)
        old_cost = float(existing[2] or 0.0)
        conn.execute("UPDATE user_blueprints SET quantity = quantity + ? WHERE id=?", (out_qty, old_id))
        if cost_per_run > 0:
            merged_cost = (
                (old_qty * old_cost + out_qty * cost_per_run) / (old_qty + out_qty)
                if old_cost > 0 and old_qty + out_qty > 0
                else cost_per_run
            )
            conn.execute("UPDATE user_blueprints SET cost_per_run = ? WHERE id=?", (merged_cost, old_id))
        messages.append(f"产出蓝图已并入库存同规格 BPC（{specs}）")
    else:
        inventory_manager.add_blueprint(
            deposit_hangar_id,
            product_type_id,
            is_bpo=False,
            me_level=me,
            te_level=te,
            runs=out_runs,
            quantity=out_qty,
            cost_per_run=cost_per_run,
            conn=conn,
        )
        messages.append(f"产出蓝图已入库（{specs}）")
    return 1


def _improve_bound_bpo_level(
    conn,
    *,
    plan_id: int,
    activity: str,
    target_level: int,
    messages: list[str],
) -> int:
    """ME/TE 研究完成：把绑定**蓝图原本**的等级提到目标等级（只升不降）。返回 1=改了。

    游戏规则（`docs/eve_wiki_knowledge_base.md`「材料效率研究」「时间效率研究」）：
    研究只能作用于蓝图原本（BPO）—— 基于蓝图拷贝不能再研究；作用对象是原本本身，
    上限 ME 10 / TE 20（`create_research_plan` 侧已夹紧）。
    """
    from services.industry.plan_job_kinds import ACTIVITY_RESEARCH_ME, ACTIVITY_RESEARCH_TE

    sql = {
        ACTIVITY_RESEARCH_ME: (
            "ME",
            "SELECT is_bpo, me_level FROM user_blueprints WHERE id=?",
            "UPDATE user_blueprints SET me_level=? WHERE id=?",
        ),
        ACTIVITY_RESEARCH_TE: (
            "TE",
            "SELECT is_bpo, te_level FROM user_blueprints WHERE id=?",
            "UPDATE user_blueprints SET te_level=? WHERE id=?",
        ),
    }.get(activity)
    if sql is None:
        return 0
    label, select_sql, update_sql = sql

    bound = get_plan_blueprints(plan_id, conn=conn)
    if not bound:
        messages.append("研究计划未绑定蓝图原本，跳过等级提升")
        return 0
    target = max(0, int(target_level or 0))
    if target <= 0:
        messages.append("研究计划没记目标等级，跳过等级提升（可在编辑计划里补上）")
        return 0

    changed = 0
    for blueprint_id in bound:
        row = conn.execute(select_sql, (blueprint_id,)).fetchone()
        if row is None or not bool(row[0]):
            messages.append("绑定的不是蓝图原本，等级不生效（游戏规则：拷贝不能再研究）")
            continue
        current = int(row[1] or 0)
        if current >= target:
            messages.append(f"蓝图原本 {label} 已是 {current} 级，无需提升（目标 {target}）")
            continue
        conn.execute(update_sql, (target, blueprint_id))
        messages.append(f"蓝图原本 {label} {current} → {target}")
        changed = 1
    return changed


def _input_blueprint_me_te(conn, plan_id: int) -> tuple[int, int]:
    """取计划绑定输入蓝图的 ME/TE（拷贝产出的 BPC 继承原图等级）。缺失 → (0, 0)。"""
    row = conn.execute(
        "SELECT ub.me_level, ub.te_level FROM user_blueprints ub "
        "JOIN plan_blueprint_bindings b ON b.blueprint_id = ub.id "
        "WHERE b.plan_id = ? ORDER BY b.blueprint_id LIMIT 1",
        (plan_id,),
    ).fetchone()
    if row is None:
        return (0, 0)
    return (int(row[0] or 0), int(row[1] or 0))


def output_per_run(product_type_id: int, activity: str = "manufacturing") -> int:
    """蓝图单流程产出量（按产物与活动取配方，缺省 1）。

    走统一入口 `get_blueprint_products`：同一产物挂测试蓝图与真实蓝图时取真实蓝图
    （碳化钨 16672 的测试蓝图是 20/轮，真实配方是 10000/轮）。连接必须带 `ref`，
    否则没有 `item` 表可用来排除测试蓝图。
    """
    from services.industry.plan_job_kinds import normalize as normalize_activity

    act = normalize_activity(activity)
    try:
        with _container().db.connect("ref", "bp") as bp_conn:
            row = get_blueprint_products(bp_conn, product_type_id, act)
            return int(row[1]) if row and row[1] else 1
    except Exception:
        log.exception("查询产出量失败 type_id=%s activity=%s", product_type_id, act)
        return 1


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
    plan_id = plan.get("id")
    if not plan_id:
        return {"ok": False, "message": "计划无 id", "deposited": 0}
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
            return _reject({"ok": False, "message": "计划不存在或已完成", "deposited": 0})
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
            return _reject({"ok": True, "message": "计划已完成", "deposited": 0})
        if db_status not in PLAN_LOCKED_STATUSES:
            return _reject(
                {
                    "ok": False,
                    "code": "not_started",
                    "message": "计划尚未启动（材料未扣减），请先启动再下线",
                    "deposited": 0,
                }
            )

        effective_actual = actual_output_runs if actual_output_runs is not None else actual_output_runs_db

        if is_science(activity) and activity == "invention" and effective_actual is None:
            return _reject(
                {
                    "ok": False,
                    "code": "need_outcome",
                    "message": "发明作业需要先填写实际产出流程数（成功）或标记发明失败",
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
                        "message": f"蓝图绑定不满足完成条件：{short}。请先在蓝图列补绑蓝图后重试。",
                        "deposited": 0,
                    }
                )
            if short:
                messages.append(f"⚠ 蓝图流程不足（{short}），已强制下线；请用全量剪贴板导入矫正账面")
                log.warning("强制完成计划 %s：%s", plan_id, short)
        elif is_science(activity):
            return _reject(
                {
                    "ok": False,
                    "code": "need_blueprint",
                    "message": "科研作业需要先绑定输入蓝图才能完成",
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
                            "message": (
                                f"声明 {need_attempts} 次尝试，绑定 BPC 仅 {available_attempts} 流程；"
                                "请补绑流程足够的 T1 蓝图拷贝，或显式强制完成（会记录流程缺口）"
                            ),
                            "deposited": 0,
                        }
                    )
                bp_attempt_short = need_attempts - available_attempts
                messages.append(
                    f"⚠ 发明流程不足：声明 {need_attempts} 次尝试，绑定 BPC 仅 {available_attempts} 流程；"
                    f"缺口 {bp_attempt_short} 已记入审计列"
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
            return _reject({"ok": True, "message": "计划已完成", "deposited": 0})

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
                        f"SELECT is_bpo, COALESCE(cost_per_run, 0) FROM user_blueprints "
                        f"WHERE id IN ({','.join('?' for _ in bound_ids)})",
                        bound_ids,
                    ).fetchall()
                    bpc_cprs = [float(r[1] or 0) for r in bpc_rows if not r[0] and float(r[1] or 0) > 0]
                    if bpc_cprs:
                        extra_cost += (sum(bpc_cprs) / len(bpc_cprs)) * total_mult
                except Exception:
                    log.debug("services/plan_execution.py:1146 suppressed exception", exc_info=True)
            cost_basis = base_mat_cost + extra_cost
            cost_price = cost_basis / max(total_qty, 1)
            inventory_manager.add_item(deposit_hangar_id, product_type_id, total_qty, round(cost_price, 2), conn=conn)
            deposited = 1
            messages.append(f"成品 {total_qty} 件已入库")
            if not cost_basis:
                source = "启动快照" if snap_total is not None else "material_cost"
                messages.append(f"⚠ {source} 成本为 0（可能未成功估值），入库成本价为 0")
        else:
            messages.append("未设置产出机库，跳过入库")

        if kind == OUTPUT_BPC and activity == "invention":
            need_left = plan_runs * plan_parallels
            for bid in bound_ids:
                take = min(need_left, int(_bp_available_runs(conn, bid)))
                if take <= 0:
                    continue
                need_left -= take
                res = consume_bpc_runs(conn, bid, take)
                if res.get("skipped"):
                    continue
                if res.get("deleted"):
                    messages.append("输入蓝图已耗尽并移除")
                else:
                    messages.append(f"输入蓝图剩余 {res.get('new_quantity')}×{res.get('new_runs')} 流程")
            if need_left > 0:
                messages.append(
                    f"⚠ 输入流程仅够 {plan_runs * plan_parallels - need_left} 次尝试，缺口 {need_left} 已记审计列"
                )
        elif not is_science(activity):
            lines_left = plan_parallels
            for bid in bound_ids:
                if lines_left <= 0:
                    break
                brow = conn.execute("SELECT is_bpo, quantity FROM user_blueprints WHERE id=?", (bid,)).fetchone()
                if not brow:
                    continue
                if brow[0]:
                    lines_left -= blueprint_line_capacity(brow[1])
                    messages.append("BPO 可无限次使用，跳过消耗")
                    continue
                cover = min(lines_left, blueprint_line_capacity(brow[1]))
                if cover <= 0:
                    continue
                lines_left -= cover
                has_hetero_runs = any(v != plan_runs for v in runs_map.values())
                use_runs = (
                    int(runs_map[bid]) if (bid in runs_map and (cover == 1 or has_hetero_runs)) else (plan_runs * cover)
                )
                res = consume_bpc_runs(conn, bid, use_runs)
                if res.get("skipped"):
                    continue
                if res.get("deleted"):
                    messages.append("绑定蓝图已耗尽并移除")
                else:
                    messages.append(f"绑定蓝图剩余 {res.get('new_quantity')}×{res.get('new_runs')} 流程")
        else:
            messages.append("科研作业不消耗输入蓝图流程")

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
                messages.append(f"已清理 {removed} 条已完成的子项产线")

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
        return {"ok": False, "code": "complete_failed", "message": "完成失败，已回滚（详见日志）", "deposited": 0}
    finally:
        if own_conn:
            conn.close()

    if own_conn and int(sub_level or 0) > 0:
        child_row = _load_plan_row(plan_id)
        if child_row is not None:
            snapshot_subitem_costs([child_row])

    return {"ok": True, "message": "；".join(messages), "deposited": deposited, "removed": removed}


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
    from services.storage import inventory_manager

    plan_id = plan.get("id")
    if not plan_id:
        return {"ok": False, "message": "计划无 id", "returned": 0, "returned_list": []}

    returned_list: list[dict] = []
    cost_map: dict[int, float] = {}
    with _container().db.connect("user") as conn:
        row = conn.execute(
            "SELECT status, mat_hangar_id, material_short, deducted_materials, material_cost_snapshot "
            "FROM production_plans WHERE id=?",
            (plan_id,),
        ).fetchone()
        if row is None:
            return {"ok": False, "message": "计划不存在", "returned": 0, "returned_list": []}
        db_status, mat_hangar_id, material_short, deducted_materials, cost_snap = row
        if db_status not in PLAN_LOCKED_STATUSES:
            return {"ok": False, "message": "仅生产中或待下线计划可撤销", "returned": 0, "returned_list": []}

        if mat_hangar_id:
            snap_unit = parse_cost_snapshot(cost_snap).get("unit") or {}
            cost_map = snap_unit if snap_unit else inventory_manager.get_hangar_cost_map(mat_hangar_id)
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
                reqs = material_requirements(plan)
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
            return {"ok": False, "message": "仅生产中或待下线计划可撤销", "returned": 0, "returned_list": []}

        for r in returned_list:
            inventory_manager.add_item(mat_hangar_id, r["type_id"], r["qty"], cost_map.get(r["type_id"], 0), conn=conn)
        _clear_plan_bindings(conn, plan_id)

    returned_total = sum(r["qty"] for r in returned_list)
    msg = "已撤销启动"
    if returned_total:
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
    if not plan_id:
        return {"ok": False, "message": "计划无 id"}
    with _container().db.connect("user") as conn:
        row = conn.execute("SELECT status FROM production_plans WHERE id=?", (plan_id,)).fetchone()
        if row is None:
            return {"ok": False, "message": "计划不存在"}
        if row[0] not in PLAN_TERMINAL_STATUSES:
            return {"ok": False, "message": "仅已完成计划可设为待生产"}
        conn.execute(
            "UPDATE production_plans SET status='pending', started_at=NULL, completed_at=NULL, "
            "deposited=0, material_short='', deducted_materials='', material_cost_snapshot='', "
            "actual_output_runs=NULL, bp_attempt_short=NULL, "
            "assigned_blueprint_id=NULL WHERE id=?",
            (plan_id,),
        )
        _clear_plan_bindings(conn, plan_id)
    return {"ok": True, "message": "已重置为待生产"}
