"""蓝图绑定产线容量、机库错位、活动规则与缺口评估。"""

from __future__ import annotations

from core.container import get_container
from core.logger import log
from services.industry.plan_bp_ops import (
    _container,
    binding_line_need,
    blueprint_line_capacity,
    get_plan_blueprints,
)


def get_plan_binding_state(plan_id: int) -> dict:
    """返回计划蓝图绑定状态：bound(已绑张数清单)、need(需覆盖的蓝图张数)、runs(每条产线流程)。

    `need` 按活动算（`binding_line_need`）：制造/反应/发明 = 并行条数；
    拷贝/研究 = 1（`parallels` 对拷贝是**产出份数**，不是产线数 —— 当成产线数会误报
    「还差 N 张 BPO」并卡住启动，见 03-6）。
    供 UI（蓝图列差几张显示/选择弹窗）与启动校验共用；关联表缺失时回退旧单值列。
    """
    with _container().db.connect("user") as conn:
        prow = conn.execute(
            "SELECT COALESCE(runs,1), COALESCE(parallels,1), COALESCE(activity,'manufacturing') "
            "FROM production_plans WHERE id=?",
            (plan_id,),
        ).fetchone()
        runs = max(int(prow[0]), 1) if prow else 1
        parallels = max(int(prow[1]), 1) if prow else 1
        activity = str(prow[2] or "manufacturing") if prow else "manufacturing"
        runs_map: dict[int, int] = {}
        try:
            rows = conn.execute(
                "SELECT blueprint_id, COALESCE(runs_used, ?) FROM plan_blueprint_bindings WHERE plan_id=? ORDER BY blueprint_id",
                (runs, plan_id),
            ).fetchall()
            bound = [int(r[0]) for r in rows]
            runs_map = {int(r[0]): max(1, int(r[1] or runs)) for r in rows}
        except Exception:
            log.debug("旧库无关联表，回退单值列", exc_info=True)
            row = conn.execute("SELECT assigned_blueprint_id FROM production_plans WHERE id=?", (plan_id,)).fetchone()
            bound = [int(row[0])] if row and row[0] else []
            if bound:
                runs_map[bound[0]] = runs
        cov = evaluate_binding_coverage(conn, bound, parallels, runs, activity=activity, runs_map=runs_map)
    return {
        "bound": bound,
        "runs_map": runs_map,
        "total_bound_runs": cov["total_bound_runs"],
        "total_runs_needed": cov["total_runs_needed"],
        "missing_runs": cov["missing_runs"],
        "has_bpo": cov["has_bpo"],
        "ready": cov["ready"],
        "need": cov["need"],
        "runs": runs,
        "capacity": cov["capacity"],
        "activity": activity,
    }


def _plan_activity(conn, plan_id: int, fallback: str = "") -> str:
    """计划的活动类型，**以库为准**。

    调用方可能只传 `{"id": …}`（部分启动、批量路径就是这样），拿不到 activity 就会让
    蓝图类型规则静默失效 —— 游戏规则不能取决于入参完整度。
    """
    row = conn.execute("SELECT COALESCE(activity,'') FROM production_plans WHERE id=?", (plan_id,)).fetchone()
    return str(row[0]) if row and row[0] else fallback


def _blueprint_kind_violation(conn, activity: str, bound_ids: list[int]) -> str:
    """绑定蓝图与活动规则不符时返回可读原因；合规 → 空串。

    游戏规则（`docs/eve_wiki_knowledge_base.md`「拷贝」）：
      - 拷贝 / 研究 → 必须绑**蓝图原本（BPO）**：基于蓝图拷贝不能再拷贝、也不能再研究；
      - 发明       → 必须绑**蓝图拷贝（BPC）**：发明只吃拷贝（BPO 不可用于发明）。
    规则表见 `services.industry.plan_job_kinds.INPUT_BLUEPRINT_RULE`。
    """
    from services.industry.plan_job_kinds import RULE_BPC_RUNS, RULE_BPO_ONLY, input_blueprint_rule
    from services.infra.ui_text import text as t

    rule = input_blueprint_rule(activity)
    if rule not in (RULE_BPO_ONLY, RULE_BPC_RUNS):
        return ""
    want_bpo = rule == RULE_BPO_ONLY
    clean_bids = [int(b) for b in bound_ids if int(b) > 0]
    bpo_map: dict[int, bool] = {}
    if clean_bids:
        ph = ",".join("?" for _ in clean_bids)
        for bid_val, is_bpo_val in conn.execute(
            f"SELECT id, is_bpo FROM user_blueprints WHERE id IN ({ph})",
            clean_bids,
        ).fetchall():
            bpo_map[int(bid_val)] = bool(is_bpo_val)
    for bid in bound_ids:
        is_bpo = bpo_map.get(int(bid))
        if is_bpo is None:
            continue
        if want_bpo and not is_bpo:
            return t(
                "选的是蓝图拷贝（BPC）：拷贝不能再拷贝、也不能再研究，请改用蓝图原本（BPO）",
                "A blueprint copy (BPC) is selected: copies cannot be copied or researched; use a blueprint original (BPO)",
            )
        if not want_bpo and is_bpo:
            return t(
                "选的是蓝图原本（BPO）：发明只能用蓝图拷贝（BPC），请先拷贝出 BPC",
                "A blueprint original (BPO) is selected: invention only uses blueprint copies (BPC); make a BPC first",
            )
    return ""


def plan_blueprint_ready(plan: dict) -> bool:
    """该计划的输入蓝图是否已就绪（按活动规则判定，取代旧的 has_image 口径）。

    规则见 services.industry.plan_job_kinds：
      - 制造/反应：BPO，或流程够本计划跑的 BPC（现状语义，绑定过即算就绪）；
      - 拷贝/研究：必须是 BPO；
      - 发明：必须是 BPC，且剩余流程 ≥ 本计划要跑的流程。

    绑定集合优先取关联表（get_plan_blueprints），回退单值列。
    """
    from services.industry.plan_job_kinds import RULE_BPC_RUNS, RULE_BPO_ONLY, input_blueprint_rule

    rule = input_blueprint_rule(plan.get("activity"))
    plan_id = plan.get("id")
    bound: list[int] = []
    if plan_id:
        try:
            bound = get_plan_blueprints(int(plan_id))
        except Exception:
            log.debug("读取计划 %s 蓝图绑定失败", plan_id, exc_info=True)
    if not bound and plan.get("assigned_blueprint_id"):
        bound = [int(plan["assigned_blueprint_id"])]
    if not bound:
        return rule not in (RULE_BPO_ONLY, RULE_BPC_RUNS)

    runs = max(int(plan.get("runs") or 1), 1)
    parallels = max(int(plan.get("parallels") or 1), 1)
    capacity = 0
    try:
        with get_container().db.connect("user") as conn:
            if _blueprint_kind_violation(conn, str(plan.get("activity") or ""), bound):
                return False
            if rule == RULE_BPC_RUNS:
                for bid in bound:
                    if _bp_per_copy_runs(conn, bid) < runs:
                        return False
            capacity = sum(min(_binding_line_capacity(conn, bid), parallels) for bid in bound)
    except Exception:
        log.debug("校验计划 %s 输入蓝图失败", plan_id, exc_info=True)
        return True
    return capacity >= parallels or rule == RULE_BPO_ONLY


def _binding_line_capacity(conn, bp_id: int) -> int:
    """库存行版：读 `user_blueprints` 后按 `blueprint_line_capacity` 算覆盖条数。"""
    row = conn.execute("SELECT quantity FROM user_blueprints WHERE id=?", (bp_id,)).fetchone()
    if not row:
        return 0
    return blueprint_line_capacity(row[0])


def _bp_per_copy_runs(conn, bp_id: int) -> int | float:
    """该绑定**每份**的流程数（校验用）：BPO → 大数（不会被消耗）；BPC → 该行的 runs。

    校验必须按**每份**判，不能按 `quantity × runs` 的总量判：一张蓝图一次只能进一个作业，
    「份数 10 × 每份 1 流程」喂不了 `runs=5` 的作业（没有哪一份有 5 流程）。
    总量口径（`_bp_available_runs`）只用于「还能喂多少流程」的展示。
    """
    row = conn.execute("SELECT is_bpo, runs FROM user_blueprints WHERE id=?", (bp_id,)).fetchone()
    if not row:
        return 0
    if row[0]:
        return 10**15
    return max(0, int(row[1] or 0))


def _bp_available_runs(conn, bp_id: int) -> int | float:
    """连接内查 BPC 可用流程 = quantity×runs；BPO 返回大数（视为无限）。"""
    row = conn.execute("SELECT is_bpo, runs, quantity FROM user_blueprints WHERE id=?", (bp_id,)).fetchone()
    if not row:
        return 0
    if row[0]:
        return 10**15
    return max(0, int(row[2] or 0) * int(row[1] or 0))


def _binding_hangar_mismatch(conn, bound_ids: list[int], mat_hangar_id: int | None) -> str | None:
    """绑定的蓝图不在计划的**材料机库**里 → 返回可读原因（含它现在在哪）；对齐/未设机库 → None。

    EVE 里作业的输入（材料 + 蓝图）必须和作业在同一个地点：改了材料机库而绑定蓝图没跟着挪，
    游戏那边就装不下这个作业 —— 所以它和「流程数不够」一样是**启动短板**，得在界面里报出来。
    """
    if not mat_hangar_id or not bound_ids:
        return None
    from services.infra.ui_text import text as t

    placeholders = ",".join("?" for _ in bound_ids)
    rows = conn.execute(
        f"SELECT ub.hangar_id, h.name FROM user_blueprints ub "
        f"LEFT JOIN hangars h ON h.id = ub.hangar_id WHERE ub.id IN ({placeholders})",
        tuple(bound_ids),
    ).fetchall()
    elsewhere: list[str] = []
    for hid, name in rows:
        if int(hid or 0) == int(mat_hangar_id):
            continue
        label = str(name or "") or t(f"机库 #{hid if hid else '?'}", f"Hangar #{hid if hid else '?'}")
        if label not in elsewhere:
            elsewhere.append(label)
    if not elsewhere:
        return None
    row = conn.execute("SELECT name FROM hangars WHERE id=?", (int(mat_hangar_id),)).fetchone()
    target = str(row[0]) if row and row[0] else t(f"机库 #{mat_hangar_id}", f"Hangar #{mat_hangar_id}")
    return t(
        (
            f"绑定蓝图不在材料机库「{target}」（现在「{'、'.join(elsewhere)}」）—— "
            "作业要用的蓝图得跟材料在同一个机库，先把它挪过去"
        ),
        (
            f'Bound blueprint is not in the material hangar "{target}" (currently in "{", ".join(elsewhere)}") — '
            "the job's blueprint must be in the same hangar as its materials; move it there first"
        ),
    )


def _binding_shortfall(
    conn,
    bound_ids: list[int],
    parallels: int,
    runs: int,
    *,
    mat_hangar_id: int | None = None,
    activity: str = "",
    runs_map: dict[int, int] | None = None,
) -> str | None:
    """校验绑定能否覆盖所需蓝图张数、且每张流程数 ≥ runs；不足返回原因，满足 None。

    **覆盖条数按容量算，不按行数**：BPO 一条顶全部、BPC 行按份数顶（见
    `blueprint_line_capacity`）—— 这样「一张图纸合成一行、份数=3」也能供 3 条线。

    `activity` 决定**需要几张**（`binding_line_need`）：制造/反应/发明按并行条数，
    拷贝/研究只要 1 张（parallels 对拷贝是产出份数，不是产线数 —— 03-6）。
    不传 activity 时按制造口径（旧行为，测试直接调本函数时保持兼容）。

    `mat_hangar_id` 传了才校验**蓝图所在机库**（见 `_binding_hangar_mismatch`）：
    启动/部分启动预览这条链传它；**完成**那条链不传 —— 货都造出来了，蓝图当时在哪
    不该拦住记账。
    """
    mismatch = _binding_hangar_mismatch(conn, bound_ids, mat_hangar_id)
    from services.infra.ui_text import text as t

    if mismatch:
        return mismatch
    cov = evaluate_binding_coverage(conn, bound_ids, parallels, runs, activity=activity, runs_map=runs_map)
    if cov["capacity"] < cov["need"]:
        return t(
            f"绑定蓝图可覆盖 {cov['capacity']} 条产线，不足 {cov['need']} 条（还差 {cov['need'] - cov['capacity']} 张）",
            f"Bound blueprints cover {cov['capacity']} lines, short of {cov['need']} (need {cov['need'] - cov['capacity']} more)",
        )
    if cov["missing_runs"] > 0:
        return t(
            f"绑定蓝图总流程不足（已凑 {cov['total_bound_runs']}/{cov['total_runs_needed']} 流程，还缺 {cov['missing_runs']} 流程）",
            f"Bound blueprints have too few total runs ({cov['total_bound_runs']}/{cov['total_runs_needed']} runs, "
            f"missing {cov['missing_runs']} runs)",
        )
    if cov["per_copy_short"] is not None:
        idx, need_r = cov["per_copy_short"]
        return t(
            f"第 {idx} 张绑定蓝图流程不足（每份需 ≥ {need_r} 流程，当前产线分配了 {need_r} 轮）",
            f"Bound blueprint #{idx} has too few runs (each copy needs ≥ {need_r} runs; this line is assigned {need_r} runs)",
        )
    return None


def evaluate_binding_coverage(
    conn,
    bound_ids: list[int],
    parallels: int,
    runs: int,
    *,
    activity: str = "",
    runs_map: dict[int, int] | None = None,
) -> dict:
    """逐张/逐产线核算绑定覆盖度与流程缺口（单一真源：支持叠放 BPC 与 BPO+BPC 混绑）。"""
    from services.industry.plan_job_kinds import RULE_BPO_ONLY, input_blueprint_rule

    need = binding_line_need(activity, parallels)
    total_runs_needed = max(1, max(1, int(parallels or 1)) * max(1, int(runs or 1)))
    is_bpo_only = input_blueprint_rule(activity) == RULE_BPO_ONLY
    capacity = 0
    lines_left = need
    total_bound_runs = 0
    has_bpo = False
    per_copy_short: tuple[int, int] | None = None

    for idx, bid in enumerate(bound_ids, 1):
        row = conn.execute(
            "SELECT is_bpo, COALESCE(runs, 0), COALESCE(quantity, 1) FROM user_blueprints WHERE id=?",
            (bid,),
        ).fetchone()
        if not row:
            continue
        is_bpo = bool(row[0])
        bp_runs = max(0, int(row[1] or 0))
        qty_i = max(1, int(row[2] or 1))
        line_cap = blueprint_line_capacity(qty_i)
        capacity += min(line_cap, need)
        covered = min(lines_left, line_cap) if lines_left > 0 else 0
        lines_left -= covered
        base_runs = max(1, int(runs or 1))
        raw_used = max(1, int(runs_map[bid])) if (runs_map and bid in runs_map) else base_runs
        if covered > 1 and raw_used > base_runs:
            per_line_need = (raw_used + covered - 1) // covered
            stack_need = raw_used
        else:
            per_line_need = raw_used
            stack_need = per_line_need * covered
        if is_bpo:
            has_bpo = True
            if is_bpo_only:
                total_bound_runs = total_runs_needed
            else:
                total_bound_runs += stack_need
        else:
            if covered > 0 and bp_runs < per_line_need and per_copy_short is None:
                per_copy_short = (idx, per_line_need)
            avail_i = bp_runs * qty_i
            if covered > 0:
                total_bound_runs += min(avail_i, stack_need)

    total_bound_runs = min(total_bound_runs, total_runs_needed)
    missing_runs = max(0, total_runs_needed - total_bound_runs)
    ready = capacity >= need and missing_runs == 0 and per_copy_short is None
    return {
        "need": need,
        "capacity": capacity,
        "total_runs_needed": total_runs_needed,
        "total_bound_runs": total_bound_runs,
        "missing_runs": missing_runs,
        "has_bpo": has_bpo,
        "per_copy_short": per_copy_short,
        "ready": ready,
    }


def misplaced_bound_blueprints(plan_ids: list[int], mat_hangar_id: int | None) -> list[dict]:
    """这些计划绑定的、**不在** `mat_hangar_id` 的蓝图行（供「改了机库后问一句要不要一起挪」）。

    每行：`{id, blueprint_type_id, name, hangar_id, hangar_name}`（id = `user_blueprints` 行 id，
    可直接喂 `inventory_manager.move_blueprints_to_hangar`）。plan_ids 为空 / 未给机库 → 空列表。

    与 `_binding_hangar_mismatch` 同一口径：那个出提示文案，这个出「能直接挪」的行。
    """
    from services.infra.ui_text import text as t

    if not plan_ids or not mat_hangar_id:
        return []
    from services.infra.name_resolver import resolve_item_names_batch

    with get_container().db.connect("user", "bp", "ref") as conn:
        placeholders = ",".join("?" for _ in plan_ids)
        rows = conn.execute(
            f"SELECT ub.id, ub.blueprint_type_id, ub.hangar_id, h.name "
            f"FROM plan_blueprint_bindings b "
            f"JOIN user_blueprints ub ON ub.id = b.blueprint_id "
            f"LEFT JOIN hangars h ON h.id = ub.hangar_id "
            f"WHERE b.plan_id IN ({placeholders}) AND COALESCE(ub.hangar_id, 0) <> ? "
            f"ORDER BY ub.id",
            (*plan_ids, int(mat_hangar_id)),
        ).fetchall()
        if not rows:
            return []
        names = resolve_item_names_batch(conn, sorted({int(r[1] or 0) for r in rows}))
        return [
            {
                "id": int(r[0]),
                "blueprint_type_id": int(r[1] or 0),
                "name": names.get(int(r[1] or 0), str(r[1] or "")),
                "hangar_id": int(r[2] or 0),
                "hangar_name": str(r[3] or "") or t(f"机库 #{r[2] or '?'}", f"Hangar #{r[2] or '?'}"),
            }
            for r in rows
        ]


def binding_shortfall(plan_id: int, *, mat_hangar_id: int | None = None) -> str | None:
    """预检该计划的蓝图绑定是否满足「一条产线一张、每张流程 ≥ runs」（+ 可选机库校验）。

    供 UI 在**调用 `start_plan` 之前**判断要不要弹「强制启动」确认 ——
    与 `plan_start_block_reason` 的注入式判定同思路，DB 访问收敛在服务层。
    不足返回原因文本；满足 / 一张未绑 / 计划不存在返回 None
    （「没绑」由 `plan_start_block_reason` 的 has_image 分支负责）。

    `mat_hangar_id`：调用方手上的**生效材料机库**（计划没设时通常是设置里的默认材料机库）。
    传了才校验蓝图所在机库；不传（完成/下线那条链）保持旧口径。
    """
    if not plan_id:
        return None
    state = get_plan_binding_state(plan_id)
    if not state["bound"]:
        return None
    with get_container().db.connect("user") as conn:
        return _binding_shortfall(
            conn,
            state["bound"],
            int(state["need"]),
            int(state["runs"]),
            mat_hangar_id=mat_hangar_id,
            activity=str(state.get("activity") or ""),
            runs_map=state.get("runs_map"),
        )
