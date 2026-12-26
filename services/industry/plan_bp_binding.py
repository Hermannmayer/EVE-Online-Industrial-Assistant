"""蓝图绑定管理、覆盖线数校验、BPC 消耗拆分、自动绑定与重同步。"""

from __future__ import annotations

from core.constants import PLAN_LOCKED_STATUSES, PLAN_TERMINAL_STATUSES
from core.logger import log


def _container():
    from services.industry import plan_execution

    return plan_execution._container()


def _placeholders(values: tuple[str, ...]) -> str:
    """状态集合 → 参数化 `IN (...)` 占位串。值必须继续作为参数传入，禁止拼进 SQL。"""
    return ",".join("?" for _ in values)


def move_bindings(conn, from_plan_id: int, to_plan_id: int, blueprint_ids: list[int]) -> int:
    """把蓝图绑定关系从一条计划**挪到**另一条（不是复制）。

    不走 `bind_blueprints`：那条路径对「被其它活跃计划占用的非 BPO」整批拒绝，
    且只返回 False 不抛异常 —— 而余量行正是活跃计划，用它必然静默失败。
    必须「移动」而非「复制」：复制会让同一张 BPC 同时挂在两条活跃计划上，
    破坏「一张 BPC 只服务一条产线」的不变式，下线时会双倍消耗流程。
    """
    if not blueprint_ids:
        return 0
    ph = ",".join("?" * len(blueprint_ids))
    cur = conn.execute(
        f"UPDATE plan_blueprint_bindings SET plan_id=? WHERE plan_id=? AND blueprint_id IN ({ph})",
        [to_plan_id, from_plan_id, *blueprint_ids],
    )
    return int(cur.rowcount)


def existing_blueprint_ids(conn, bp_ids: list[int]) -> set[int]:
    """过滤出确实存在于 `user_blueprints` 的绑定 id。

    逐线计算只认存在的蓝图（`plan_service._line_levels` 的 `b in bp_level`），
    切分绑定前必须用同一口径，否则悬空绑定会让「前 N 条」与实际参与计算的线错位。
    """
    if not bp_ids:
        return set()
    ph = ",".join("?" * len(bp_ids))
    return {int(r[0]) for r in conn.execute(f"SELECT id FROM user_blueprints WHERE id IN ({ph})", list(bp_ids))}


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
    for bid in bound_ids:
        row = conn.execute("SELECT is_bpo FROM user_blueprints WHERE id=?", (bid,)).fetchone()
        if row is None:
            continue
        is_bpo = bool(row[0])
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
        with _container().db.connect("user") as conn:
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


def bind_blueprint(plan_id: int, blueprint_id: int) -> bool:
    """把一张库存蓝图绑定到计划（单条产线）。BPC 已被其他活跃计划占用时拒绝；BPO 可共享。"""
    return bind_blueprints(plan_id, [blueprint_id])


def bind_blueprints(
    plan_id: int,
    blueprint_ids: list[int],
    *,
    runs_by_bp: dict[int, int] | None = None,
) -> bool:
    """全量替换绑定：一条产线一张蓝图。

    勾选集即最终绑定集（先清空 plan_id 全部关联行再写入），避免换绑残留旧行：
    任一张仍是 UBP 的被其他活跃计划占用 → 拒绝整批（原绑定不动）。
    runs_used 默认取该计划 runs；传入 runs_by_bp 时允许每张蓝图记录独立分配流程数。
    绑定成功后把首个蓝图镜像到单列 assigned_blueprint_id（兼容旧单列口径消费方）。
    """
    if not plan_id:
        return False
    with _container().db.connect("user") as conn:
        prow = conn.execute(
            "SELECT COALESCE(runs,1), COALESCE(parallels,1), COALESCE(activity,'manufacturing') "
            "FROM production_plans WHERE id=?",
            (plan_id,),
        ).fetchone()
        if prow is None:
            return False
        runs = max(int(prow[0]), 1)
        parallels = max(int(prow[1]), 1)
        activity = str(prow[2] or "manufacturing")
        max_lines = binding_line_need(activity, parallels)
        if len(blueprint_ids) > max_lines:
            log.warning("绑定蓝图 %d 张超过需求产线 %d 条（截断为前 %d 张）", len(blueprint_ids), max_lines, max_lines)
            blueprint_ids = blueprint_ids[:max_lines]
        for bp_id in blueprint_ids:
            row = conn.execute("SELECT is_bpo FROM user_blueprints WHERE id=?", (bp_id,)).fetchone()
            if row is None or row[0]:
                continue
            cur = conn.execute(
                "SELECT COUNT(*) FROM plan_blueprint_bindings b "
                "JOIN production_plans pp ON pp.id=b.plan_id "
                f"WHERE b.blueprint_id=? AND b.plan_id<>? "
                f"AND pp.status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})",
                (bp_id, plan_id, *PLAN_TERMINAL_STATUSES),
            )
            if cur.fetchone()[0] > 0:
                return False
        try:
            conn.execute("DELETE FROM plan_blueprint_bindings WHERE plan_id=?", (plan_id,))
        except Exception:
            log.debug("旧库无 plan_blueprint_bindings 表，跳过清空", exc_info=True)
        for bp_id in blueprint_ids:
            try:
                per_bp_runs = max(1, int(runs_by_bp.get(int(bp_id), runs))) if runs_by_bp else runs
                conn.execute(
                    "INSERT OR REPLACE INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?,?,?)",
                    (plan_id, bp_id, per_bp_runs),
                )
            except Exception:
                log.debug("写入关联表失败，跳过该张", exc_info=True)
        first = blueprint_ids[0] if blueprint_ids else None
        conn.execute("UPDATE production_plans SET assigned_blueprint_id=? WHERE id=?", (first, plan_id))
    return True


def bind_blueprints_many(bindings: list[tuple[int, list[int]]]) -> bool:
    """批量全量替换绑定多计划（一次连接/事务）。

    bindings: [(plan_id, [blueprint_id, ...]), ...]。被其他活跃计划占用的 BPC → 该计划整体跳过。
    """
    if not bindings:
        return False
    ok = True
    with _container().db.connect("user") as conn:
        for plan_id, bp_ids in bindings:
            if not plan_id or not bp_ids:
                ok = False
                continue
            prow = conn.execute(
                "SELECT COALESCE(runs,1), COALESCE(parallels,1), COALESCE(activity,'manufacturing') "
                "FROM production_plans WHERE id=?",
                (plan_id,),
            ).fetchone()
            if prow is None:
                ok = False
                continue
            runs = max(int(prow[0]), 1)
            parallels = max(int(prow[1]), 1)
            activity = str(prow[2] or "manufacturing")
            max_lines = binding_line_need(activity, parallels)
            bp_ids = bp_ids[:max_lines]
            bad = False
            for bp_id in bp_ids:
                brow = conn.execute("SELECT is_bpo FROM user_blueprints WHERE id=?", (bp_id,)).fetchone()
                if brow is None or brow[0]:
                    continue
                cur = conn.execute(
                    "SELECT COUNT(*) FROM plan_blueprint_bindings b "
                    "JOIN production_plans pp ON pp.id=b.plan_id "
                    f"WHERE b.blueprint_id=? AND b.plan_id<>? "
                    f"AND pp.status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})",
                    (bp_id, plan_id, *PLAN_TERMINAL_STATUSES),
                )
                if cur.fetchone()[0] > 0:
                    bad = True
                    break
            if bad:
                ok = False
                continue
            try:
                conn.execute("DELETE FROM plan_blueprint_bindings WHERE plan_id=?", (plan_id,))
            except Exception:
                log.debug("旧库无关联表，跳过清空", exc_info=True)
            for bp_id in bp_ids:
                try:
                    conn.execute(
                        "INSERT OR REPLACE INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?,?,?)",
                        (plan_id, bp_id, runs),
                    )
                except Exception:
                    log.debug("写入关联表失败，跳过该张", exc_info=True)
            conn.execute("UPDATE production_plans SET assigned_blueprint_id=? WHERE id=?", (bp_ids[0], plan_id))
    return ok


def get_plan_binding_state(plan_id: int) -> dict:
    """返回计划蓝图绑定状态：bound(已绑张数清单)、need(需覆盖的蓝图张数)、runs(每条产线流程)。

    `need` 按活动算（`binding_line_need`）：制造/反应/发明 = 并行条数；
    拷贝/研究 = 1（`parallels` 对拷贝是**产出份数**，不是产线数 —— 当成产线数会误报
    「还差 N 张 BPO」并卡住启动，见 03-6）。
    供 UI（蓝图列差几张显示/选择弹窗）与启动校验共用；关联表缺失时回退旧单值列。
    """
    with _container().db.connect("user") as conn:
        prow = conn.execute(
            "SELECT COALESCE(runs,1), COALESCE(parallels,1) FROM production_plans WHERE id=?", (plan_id,)
        ).fetchone()
        runs = max(int(prow[0]), 1) if prow else 1
        parallels = max(int(prow[1]), 1) if prow else 1
        activity = _plan_activity(conn, plan_id)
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
        need = binding_line_need(activity, parallels)
        total_runs_needed = max(1, runs * parallels)
        capacity = sum(min(_binding_line_capacity(conn, bid), need) for bid in bound)
        has_bpo = False
        bound_avail_runs = 0
        for bid in bound:
            row_bp = conn.execute(
                "SELECT is_bpo, COALESCE(runs, 0), COALESCE(quantity, 1) FROM user_blueprints WHERE id=?",
                (bid,),
            ).fetchone()
            if not row_bp:
                continue
            if bool(row_bp[0]):
                has_bpo = True
            else:
                avail_i = max(0, int(row_bp[1] or 0) * max(1, int(row_bp[2] or 1)))
                bound_avail_runs += min(avail_i, max(1, int(runs_map.get(bid, runs))))
        if has_bpo:
            total_bound_runs = total_runs_needed
            missing_runs = 0
        else:
            total_bound_runs = min(sum(runs_map.values()), bound_avail_runs) if bound else 0
            missing_runs = max(0, total_runs_needed - total_bound_runs)
        ready = capacity >= need and missing_runs == 0
    return {
        "bound": bound,
        "runs_map": runs_map,
        "total_bound_runs": total_bound_runs,
        "total_runs_needed": total_runs_needed,
        "missing_runs": missing_runs,
        "has_bpo": has_bpo,
        "ready": ready,
        "need": need,
        "runs": runs,
        "capacity": capacity,
        "activity": activity,
    }


def binding_line_need(activity: str | None, parallels: int) -> int:
    """绑定校验需要覆盖的**蓝图张数**（单一真源，启动/完成/重对齐/UI 共用）。

    拷贝/研究的输入是「一个作业」：`parallels` 对它们是产出份数（拷贝）或恒 1（研究），
    不是并行产线数 → 只要 1 张 BPO。制造/反应/发明按覆盖条数凑够 `parallels` 条线。
    """
    from services.industry.plan_job_kinds import RULE_BPO_ONLY, input_blueprint_rule

    if input_blueprint_rule(activity) == RULE_BPO_ONLY:
        return 1
    return max(int(parallels or 1), 1)


def blueprint_line_capacity(quantity: int | None) -> int:
    """一条蓝图记录能覆盖**几条并行产线** = 该行**份数**（quantity）。

    游戏规则：一张蓝图（BPO 还是 BPC 都一样）同一时刻只能进**一个**作业，所以并行 N 条线
    就要 N 张蓝图。导入路径每张蓝图写一行、quantity=1；而发明/拷贝产出的 BPC 会按同规格
    **合并成一行**（quantity=N）—— 那种堆必须能供 N 条线，否则「用发明出来的 T2 BPC 并行
    造 T2 物品」会被误判成蓝图不足。

    与 `_bp_available_runs` 的区别：那个算「还能喂多少**流程**」（BPO 视为无限，因为 BPO
    不会被消耗）；这里算的是「能顶几条**产线**」。
    """
    return max(0, int(quantity or 0))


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
    need = binding_line_need(activity, parallels)
    capacity = 0
    for bid in bound_ids:
        capacity += min(_binding_line_capacity(conn, bid), need)
    if capacity < need:
        return t(
            f"绑定蓝图可覆盖 {capacity} 条产线，不足 {need} 条（还差 {need - capacity} 张）",
            f"Bound blueprints cover {capacity} lines, short of {need} (need {need - capacity} more)",
        )
    total_runs_needed = max(1, parallels * runs)
    total_avail = 0
    has_bpo = False
    for bid in bound_ids:
        avail_r = _bp_available_runs(conn, bid)
        if avail_r >= 10**14:
            has_bpo = True
            break
        total_avail += min(int(avail_r), total_runs_needed)
    if not has_bpo and total_avail < total_runs_needed:
        return t(
            f"绑定蓝图总流程不足（已凑 {total_avail}/{total_runs_needed} 流程，还缺 {total_runs_needed - total_avail} 流程）",
            f"Bound blueprints have too few total runs ({total_avail}/{total_runs_needed} runs, "
            f"missing {total_runs_needed - total_avail} runs)",
        )
    if not has_bpo:
        for i, bid in enumerate(bound_ids, 1):
            need_r = max(1, int(runs_map[bid])) if (runs_map and bid in runs_map) else runs
            if _bp_per_copy_runs(conn, bid) < need_r:
                return t(
                    f"第 {i} 张绑定蓝图流程不足（每份需 ≥ {need_r} 流程，当前产线分配了 {need_r} 轮）",
                    f"Bound blueprint #{i} has too few runs (each copy needs ≥ {need_r} runs; this line is assigned {need_r} runs)",
                )
    return None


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

    with _container().db.connect("user", "bp", "ref") as conn:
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
    with _container().db.connect("user") as conn:
        return _binding_shortfall(
            conn,
            state["bound"],
            int(state["need"]),
            int(state["runs"]),
            mat_hangar_id=mat_hangar_id,
            activity=str(state.get("activity") or ""),
            runs_map=state.get("runs_map"),
        )


def get_plan_runs_map(conn, plan_id: int, default_runs: int = 1) -> dict[int, int]:
    """返回计划绑定的每张蓝图独立分配流程数 `{blueprint_id: runs_used}`；表缺失时返回空字典。"""
    if not plan_id:
        return {}
    fallback = max(1, int(default_runs or 1))
    try:
        rows = conn.execute(
            "SELECT blueprint_id, COALESCE(runs_used, ?) FROM plan_blueprint_bindings WHERE plan_id=?",
            (fallback, int(plan_id)),
        ).fetchall()
        return {int(r[0]): max(1, int(r[1] or fallback)) for r in rows}
    except Exception:
        log.debug("读取计划 %s 蓝图 runs_used 失败，返回空字典", plan_id, exc_info=True)
        return {}


def get_plan_blueprints(plan_id: int, *, conn=None) -> list[int]:
    """返回计划绑定的库存蓝图 id 列表（关联表；无关联表时回退旧单值列）。

    在已有事务/SAVEPOINT 内调用时应传入 `conn`，避免另开连接读不到未提交写入或触发自锁。
    """

    def _query(c) -> list[int]:
        try:
            rows = c.execute("SELECT blueprint_id FROM plan_blueprint_bindings WHERE plan_id=?", (plan_id,)).fetchall()
            if rows:
                return [r[0] for r in rows]
        except Exception:
            log.debug("旧库无 plan_blueprint_bindings 表，回退单值列", exc_info=True)
        row = c.execute("SELECT assigned_blueprint_id FROM production_plans WHERE id=?", (plan_id,)).fetchone()
        return [row[0]] if row and row[0] else []

    if conn is not None:
        return _query(conn)
    with _container().db.connect("user") as c:
        return _query(c)


def _clear_plan_bindings(conn, plan_id: int) -> None:
    """清空计划的多蓝图绑定关联行（兼容旧库无关联表）。"""
    try:
        conn.execute("DELETE FROM plan_blueprint_bindings WHERE plan_id=?", (plan_id,))
    except Exception:
        log.debug("旧库无 plan_blueprint_bindings 表，跳过清空 plan=%s", plan_id, exc_info=True)


def release_blueprint(plan_id: int) -> bool:
    """计划取消/删除/回退时释放占用（清空关联表与旧单值列）。

    应用层模型：绑定不消耗流程，完成后才消耗——取消/回退只释放绑定、BPC 流程原样回到库存可再绑
    （与游戏"启动即扣流程"不同，提示文案需写明；已启动产线若确已在游戏中开造，须按游戏侧流程消耗为准）。
    """
    if not plan_id:
        return False
    with _container().db.connect("user") as conn:
        _clear_plan_bindings(conn, plan_id)
        conn.execute("UPDATE production_plans SET assigned_blueprint_id=NULL WHERE id=?", (plan_id,))
    return True


def get_occupied_blueprint_ids(db=None, *, exclude_plan_id: int | None = None) -> set[int]:
    """返回被活跃计划（非 completed/done）占用的 user_blueprints.id 集合。

    兼容多蓝图关联表（plan_blueprint_bindings）与旧单值列（assigned_blueprint_id）。
    exclude_plan_id: 传入计划 id 时排除其自身占用（查询本计划可选项时不把自己算作已占用）。
    """
    db_mgr = db or _container().db
    occupied: set[int] = set()
    with db_mgr.connect("user") as conn:
        try:
            rows = conn.execute(
                "SELECT DISTINCT b.blueprint_id FROM plan_blueprint_bindings b "
                "JOIN production_plans pp ON pp.id=b.plan_id "
                f"WHERE pp.status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})"
                + (" AND b.plan_id<>?" if exclude_plan_id is not None else ""),
                (*(PLAN_TERMINAL_STATUSES), *((exclude_plan_id,) if exclude_plan_id is not None else ())),
            ).fetchall()
            occupied = {r[0] for r in rows}
        except Exception:
            log.debug("旧库无 plan_blueprint_bindings 表，回退单值列", exc_info=True)
        try:
            rows = conn.execute(
                "SELECT DISTINCT assigned_blueprint_id FROM production_plans "
                f"WHERE assigned_blueprint_id IS NOT NULL AND status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})"
                + (" AND id<>?" if exclude_plan_id is not None else ""),
                (*(PLAN_TERMINAL_STATUSES), *((exclude_plan_id,) if exclude_plan_id is not None else ())),
            ).fetchall()
            occupied.update(r[0] for r in rows if r[0] is not None)
        except Exception:
            log.debug("旧库无 production_plans 表，跳过单值列占用", exc_info=True)
    return occupied


def get_running_occupied_blueprint_ids(db=None) -> set[int]:
    """返回被已运行或待下线产线（in_progress/running/ready）占用的 user_blueprints.id 集合。"""
    db_mgr = db or _container().db
    occupied: set[int] = set()
    ph = _placeholders(PLAN_LOCKED_STATUSES)
    with db_mgr.connect("user") as conn:
        try:
            rows = conn.execute(
                "SELECT DISTINCT b.blueprint_id FROM plan_blueprint_bindings b "
                "JOIN production_plans pp ON pp.id=b.plan_id "
                f"WHERE pp.status IN ({ph})",
                PLAN_LOCKED_STATUSES,
            ).fetchall()
            occupied = {r[0] for r in rows}
        except Exception:
            log.debug("旧库无 plan_blueprint_bindings 表，回退单值列", exc_info=True)
        try:
            rows = conn.execute(
                "SELECT DISTINCT assigned_blueprint_id FROM production_plans "
                f"WHERE assigned_blueprint_id IS NOT NULL AND status IN ({ph})",
                PLAN_LOCKED_STATUSES,
            ).fetchall()
            occupied.update(r[0] for r in rows if r[0] is not None)
        except Exception:
            log.debug("旧库无 production_plans 表，跳过单值列占用", exc_info=True)
    return occupied


def find_available_blueprints(conn, blueprint_type_id: int) -> list[dict]:
    """按蓝图类型列出库存蓝图（含占用标注/可用流程）。

    conn 需 ATTACH user/bp/ref。available_runs: BPO=INF，BPC=quantity×runs。
    """
    occupied = _occupied_ids(conn)
    rows = conn.execute(
        """
        SELECT ub.id, ub.hangar_id, ub.is_bpo, ub.me_level, ub.te_level,
               ub.runs, ub.quantity, ub.notes, h.name
        FROM user_blueprints ub
        LEFT JOIN hangars h ON ub.hangar_id = h.id
        WHERE ub.blueprint_type_id = ?
        ORDER BY ub.is_bpo DESC, ub.me_level DESC, ub.te_level DESC
        """,
        (blueprint_type_id,),
    ).fetchall()
    result = []
    for r in rows:
        is_bpo = bool(r[2])
        result.append(
            {
                "id": r[0],
                "hangar_id": r[1],
                "is_bpo": is_bpo,
                "me_level": r[3],
                "te_level": r[4],
                "runs": r[5],
                "quantity": r[6],
                "notes": r[7],
                "hangar_name": r[8] or "",
                "available_runs": float("inf") if is_bpo else max(0, int(r[6] or 0) * int(r[5] or 0)),
                "occupied": r[0] in occupied,
            }
        )
    return result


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


def _occupied_ids(conn, *, exclude_plan_id: int | None = None) -> set[int]:
    """连接内查询占用蓝图 id 集合（兼容关联表与旧单值列）。"""
    occupied: set[int] = set()
    excluded = (exclude_plan_id,) if exclude_plan_id is not None else ()
    try:
        rows = conn.execute(
            "SELECT DISTINCT b.blueprint_id FROM plan_blueprint_bindings b "
            "JOIN production_plans pp ON pp.id=b.plan_id "
            f"WHERE pp.status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})"
            + (" AND b.plan_id<>?" if exclude_plan_id is not None else ""),
            (*PLAN_TERMINAL_STATUSES, *excluded),
        ).fetchall()
        occupied = {r[0] for r in rows}
    except Exception:
        log.debug("旧库无 plan_blueprint_bindings 表，回退单值列", exc_info=True)
    rows = conn.execute(
        "SELECT DISTINCT assigned_blueprint_id FROM production_plans "
        f"WHERE assigned_blueprint_id IS NOT NULL AND status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})"
        + (" AND id<>?" if exclude_plan_id is not None else ""),
        (*PLAN_TERMINAL_STATUSES, *excluded),
    ).fetchall()
    occupied.update(r[0] for r in rows)
    return occupied


def _available_blueprint_options(plan: dict) -> list[dict]:
    """该计划**要绑的那张蓝图**的库存可选行（**不过滤占用**，每条带 `occupied` / `available_runs`）。

    目标蓝图按活动解析（`plan_aggregator.plan_input_blueprint_type_id`，与「绑定库存蓝图」
    弹窗同一口径）：制造/反应 → 该产物的蓝图；拷贝/研究 → 被操作的那张 BPO；
    **发明 → 由产物那张 T2 反查出的 T1**。

    **占用过滤留给调用方**：`_auto_bind_blueprints` 只挑没被占的；而「按当前绑定重新对齐」
    （`resync_plan_bindings`）必须连**本计划自己绑的那张**也看得见 —— 那种行也带
    `occupied`，滤掉就会把现有绑定当成「不可用」而误判成需要重挑。
    """
    from services.industry.plan_aggregator import plan_input_blueprint_type_id

    with _container().db.connect("user", "bp", "ref") as conn:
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
    with _container().db.connect("user") as conn:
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
