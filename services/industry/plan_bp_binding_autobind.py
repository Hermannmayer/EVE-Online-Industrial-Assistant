"""BPC 消耗拆分与自动选图、绑定重同步。"""

from __future__ import annotations

from core.container import get_container
from services.industry.plan_bp_binding_analysis import get_plan_binding_state
from services.industry.plan_bp_ops import (
    bind_blueprints,
    binding_line_need,
    blueprint_line_capacity,
    find_available_blueprints,
)


def consume_bpc_runs(conn, bp_id: int, runs_used: int) -> dict:
    """完成时消耗 BPC 剩余流程；BPO 无操作。

    conn 需为 user 库连接（含事务）。返回 {"deleted", "new_quantity", "new_runs", "skipped"}。
    """
    row = conn.execute(
        "SELECT is_bpo, COALESCE(runs,0), COALESCE(quantity,1), hangar_id, blueprint_type_id, "
        "COALESCE(me_level,0), COALESCE(te_level,0), COALESCE(notes,''), COALESCE(cost_per_run,0) "
        "FROM user_blueprints WHERE id=?",
        (bp_id,),
    ).fetchone()
    if not row:
        return {"deleted": False, "new_quantity": 0, "new_runs": 0, "skipped": True, "consumed": 0}
    is_bpo, runs, quantity, hangar_id, blueprint_type_id, me_level, te_level, notes, cost_per_run = row
    if is_bpo:
        return {"deleted": False, "new_quantity": quantity, "new_runs": runs, "skipped": True, "consumed": 0}
    runs_i = max(int(runs), 1)
    qty_i = max(int(quantity), 0)
    used_i = max(int(runs_used), 0)
    old_total = qty_i * runs_i
    if used_i >= old_total:
        conn.execute("DELETE FROM user_blueprints WHERE id=?", (bp_id,))
        return {
            "deleted": True,
            "new_quantity": 0,
            "new_runs": 0,
            "skipped": False,
            "consumed": old_total,
            "cost_per_run": float(cost_per_run or 0),
        }
    remaining = old_total - used_i
    full = remaining // runs_i
    rem = remaining % runs_i
    if rem == 0:
        conn.execute("UPDATE user_blueprints SET quantity=?, runs=? WHERE id=?", (full, runs_i, bp_id))
        return {
            "deleted": False,
            "new_quantity": full,
            "new_runs": runs_i,
            "skipped": False,
            "consumed": used_i,
            "cost_per_run": float(cost_per_run or 0),
        }
    if full > 0:
        # 保留 full 张满流程副本，同时拆分出 1 张剩余 rem 流程的独立 BPC 行，避免单张 runs 超出上限
        conn.execute("UPDATE user_blueprints SET quantity=?, runs=? WHERE id=?", (full, runs_i, bp_id))
        conn.execute(
            "INSERT INTO user_blueprints "
            "(hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes, cost_per_run) "
            "VALUES (?, ?, 0, ?, ?, ?, 1, ?, ?)",
            (hangar_id, blueprint_type_id, me_level, te_level, rem, notes, cost_per_run),
        )
        return {
            "deleted": False,
            "new_quantity": full,
            "new_runs": runs_i,
            "partial_runs": rem,
            "skipped": False,
            "consumed": used_i,
            "cost_per_run": float(cost_per_run or 0),
        }
    conn.execute("UPDATE user_blueprints SET quantity=1, runs=? WHERE id=?", (rem, bp_id))
    return {
        "deleted": False,
        "new_quantity": 1,
        "new_runs": rem,
        "skipped": False,
        "consumed": used_i,
        "cost_per_run": float(cost_per_run or 0),
    }


def _split_bpc_consumption(quantity: int, runs: int, used: int) -> tuple[int, int | None]:
    """纯函数：消耗 used 流程后返回应保留的 (数量, 每张剩余流程)。

    规则：整份消耗 copies=used//runs 张，余量再部分消耗 1 张；
    剩余总流程 ≤0 返回 (0, None)（调用方删行）；
    余量为 0 时保留整份张数；有余量时坍缩为单张（runs=剩余总数），保持 me/te 不变。
    """
    runs = max(int(runs), 1)
    quantity = max(int(quantity), 0)
    used = max(int(used), 0)
    total = quantity * runs
    if used >= total:
        return 0, None
    remaining = total - used
    full = remaining // runs
    rem = remaining % runs
    if rem == 0:
        return full, runs
    return 1, remaining


def _available_blueprint_options(plan: dict) -> list[dict]:
    """该计划**要绑的那张蓝图**的库存可选行（**不过滤占用**，每条带 `occupied` / `available_runs`）。

    目标蓝图按活动解析（`plan_aggregator.plan_input_blueprint_type_id`，与「绑定库存蓝图」
    弹窗同一口径）：制造/反应 → 该产物的蓝图；拷贝/研究 → 被操作的那张 BPO；
    **发明 → 由产物那张 T2 反查出的 T1**。

    **占用过滤留给调用方**：`_auto_bind_blueprints` 只挑没被占的；而「按当前绑定重新对齐」
    （`resync_plan_bindings`）必须连**本计划自己绑的那张**也看得见 —— 那种行也带
    `occupied`，滤掉就会把现有绑定当成「不可用」而误判成需要重挑。
    """
    from services.industry.plan_aggregator_requirements import plan_input_blueprint_type_id

    with get_container().db.connect("user", "bp", "ref") as conn:
        target_bp = plan_input_blueprint_type_id(conn, plan)
        if not target_bp:
            return []
        return find_available_blueprints(conn, int(target_bp))


def _blueprint_capable(option: dict, rule: str, runs: int) -> bool:
    """这张蓝图是否满足活动的类型规则与流程要求（规则见 services.industry.plan_job_kinds）。"""
    from services.industry.plan_job_kinds import RULE_BPC_RUNS, RULE_BPO_ONLY

    if rule == RULE_BPO_ONLY:
        return bool(option.get("is_bpo"))
    per_copy = option.get("runs") if "runs" in option else option.get("available_runs")
    if rule == RULE_BPC_RUNS:
        return not option.get("is_bpo") and int(per_copy or 0) >= runs
    return bool(option.get("is_bpo")) or int(per_copy or 0) >= runs


def _auto_bind_blueprints(plan: dict) -> list[int]:
    """自动选最优库存蓝图。返回应绑定的库存蓝图 id 清单（按活动规则）。

    活动规则（services.industry.plan_job_kinds）：
      - 制造/反应：BPO 优先，其次 ME 最高的够用 BPC；并行几条线绑几张，每张流程 ≥ runs。
      - 拷贝/研究：**只挑 BPO**（BPC 不可再拷贝或研究）。
      - 发明：**只挑 BPC**（且流程 ≥ runs），BPO 不能用于发明。

    只选未被其他活跃计划占用的蓝图；库存不足时返回已凑到的张数，
    由调用方经 _binding_shortfall / plan_blueprint_ready 提示补绑。
    """
    from services.industry.plan_job_kinds import RULE_BPC_RUNS, RULE_BPO_ONLY, input_blueprint_rule

    product_type_id = plan.get("product_type_id")
    blueprint_type_id = plan.get("blueprint_type_id")
    if not product_type_id and not blueprint_type_id:
        return []
    runs = max(int(plan.get("runs", 1)), 1)
    parallels = max(int(plan.get("parallels", 1)), 1)
    rule = input_blueprint_rule(plan.get("activity"))

    options = [o for o in _available_blueprint_options(plan) if not o.get("occupied")]
    if not options:
        return []

    if rule == RULE_BPO_ONLY:
        picks = [o for o in options if o.get("is_bpo")]
    elif rule == RULE_BPC_RUNS:
        capable = [
            o
            for o in options
            if not o.get("is_bpo") and int((o.get("runs") if "runs" in o else o.get("available_runs")) or 0) >= runs
        ]
        capable.sort(key=lambda b: (b.get("me_level", 0), b.get("te_level", 0)), reverse=True)
        picks = capable
    else:
        picks = [o for o in options if o.get("is_bpo")]
        if len(picks) < parallels:
            capable = [
                o
                for o in options
                if not o.get("is_bpo") and int((o.get("runs") if "runs" in o else o.get("available_runs")) or 0) >= runs
            ]
            capable.sort(key=lambda b: (b.get("me_level", 0), b.get("te_level", 0)), reverse=True)
            picks.extend(capable)
    if rule == RULE_BPO_ONLY:
        return [int(picks[0]["id"])] if picks else []
    out: list[int] = []
    capacity = 0
    for option in picks:
        out.append(int(option["id"]))
        capacity += min(blueprint_line_capacity(option.get("quantity")), parallels)
        if capacity >= parallels:
            break
    return out


def _load_plan_binding_context(plan_id: int) -> dict | None:
    """加载自动绑定与重对齐共用的计划最小上下文。"""
    with get_container().db.connect("user") as conn:
        row = conn.execute(
            "SELECT product_type_id, blueprint_type_id, COALESCE(runs,1), COALESCE(parallels,1), COALESCE(activity,'') "
            "FROM production_plans WHERE id=?",
            (plan_id,),
        ).fetchone()
    if row is None:
        return None
    product_type_id, blueprint_type_id, runs, parallels, activity = row
    return {
        "id": plan_id,
        "product_type_id": product_type_id,
        "blueprint_type_id": blueprint_type_id,
        "runs": max(int(runs), 1),
        "parallels": max(int(parallels), 1),
        "activity": activity,
    }


def ensure_plan_auto_bind(plan_id: int) -> bool:
    """计划尚无绑定且库存有可用蓝图时，自动绑定并行所需张数。返回是否新绑。

    供添加计划 / 重建子项后调用；已绑定或库存不足则不动。
    """
    if not plan_id or plan_id <= 0:
        return False
    if get_plan_binding_state(plan_id)["bound"]:
        return False
    plan = _load_plan_binding_context(plan_id)
    if plan is None:
        return False
    picks = _auto_bind_blueprints(plan)
    if not picks:
        return False
    bind_blueprints(plan_id, picks)
    return True


def resync_plan_bindings(plan_id: int) -> bool:
    """按计划当前的 runs/parallels **重新对齐**蓝图绑定；返回是否改动了绑定。

    与 `ensure_plan_auto_bind` 的分工：那个只在**零绑定**时动手（建计划用），所以
    「原来绑 1 张、并行改成 3 条」或「流程改成 20、绑的那张只有 10 流程」都不会补 ——
    要等启动时才报蓝图不足。**改流程 / 改并行后就该调本函数**。

    现有绑定仍然合规且够用 → 一根不动（不打扰用户的手工选择，也避免来回抢图）；
    不够或多余 → 以「够用的现有绑定优先」重挑，补位沿用 `_auto_bind_blueprints` 的规则。
    """
    from services.industry.plan_job_kinds import input_blueprint_rule

    if not plan_id or plan_id <= 0:
        return False
    plan = _load_plan_binding_context(plan_id)
    if plan is None:
        return False
    runs = plan["runs"]
    parallels = plan["parallels"]
    activity = plan["activity"]
    rule = input_blueprint_rule(activity)
    target_lines = binding_line_need(activity, parallels)
    current = get_plan_binding_state(plan_id)["bound"]

    options = _available_blueprint_options(plan)
    by_id = {int(o["id"]): o for o in options}

    def _capacity_of(blueprint_id: int) -> int:
        option = by_id.get(blueprint_id)
        if option is None:
            return 0
        return min(blueprint_line_capacity(option.get("quantity")), target_lines)

    keep: list[int] = []
    covered = 0
    for bid in current:
        option = by_id.get(bid)
        if option is None or not _blueprint_capable(option, rule, runs):
            continue
        keep.append(bid)
        covered += _capacity_of(bid)
        if covered >= target_lines:
            break
    if covered >= target_lines and len(keep) == len(current):
        return False

    final: list[int] = []
    capacity = 0
    for bid in keep + [b for b in _auto_bind_blueprints(plan) if b not in keep]:
        lines = _capacity_of(bid)
        if lines <= 0:
            continue
        final.append(bid)
        capacity += lines
        if capacity >= target_lines:
            break
    if set(final) == set(current):
        return False
    bind_blueprints(plan_id, final)
    return True
