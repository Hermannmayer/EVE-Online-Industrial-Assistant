"""计划开工预检、材料需求校验与扣减、部分开工预览与状态/机库闸门检查。"""

from __future__ import annotations

import math

from core.constants import PLAN_TERMINAL_STATUSES, PLAN_UNFINISHED_STATUSES
from core.logger import log
from services.industry.plan_bp_binding import (
    _binding_shortfall,
    _placeholders,
    existing_blueprint_ids,
    get_plan_runs_map,
)


def _container():
    from core.container import get_container

    return get_container()


class MaterialRequirementError(RuntimeError):
    """材料需求计算失败（评分链路异常）。

    `material_requirements(strict=True)` 抛出；启动闸门据此**拒绝启动**，
    不允许把「算不出需求」当成「零需求」静默放行（那会不校验、不扣料直接写 in_progress，
    完成时照常入库 —— 材料守恒被无声破坏，见 03-9）。
    """


#: 03-10：无材料机库时的统一拒绝文案（启动 / 部分启动 / 部分启动预览三处共用，防口径漂移）。
_MATERIAL_HANGAR_MISSING = (
    "未设置材料机库，无法扣料启动。请先编辑计划（右键 →「编辑计划」）"
    "设置材料机库后重试：材料从该机库扣减，撤销启动时按同一机库返还。"
)


#: 启动被状态拦下时的错误码/文案（错误码优先级：状态先于材料/蓝图 —— 03-7）
_START_STATUS_REJECTIONS: dict[str, tuple[str, str]] = {
    "in_progress": ("already_started", "计划已在生产中"),
    "running": ("already_started", "计划已在生产中"),
    "ready": ("already_ready", "计划已到期待下线，不能再次启动（请直接完成或先撤销启动）"),
    "completed": ("already_completed", "计划已完成，请先重置为生产中"),
    "done": ("already_completed", "计划已完成，请先重置为生产中"),
}


def material_requirements(plan: dict, *, strict: bool = False) -> list[dict]:
    """计算计划总材料需求 [{type_id, name, need}]。

    口径按活动分派（见 services.industry.plan_job_kinds）：
      - 制造/反应：每轮量 × runs × parallels（现状不变）；
      - 科研作业：**直接用评分返回的量**——科研分支的 materials 已经按作业次数
        （发明=尝试次数、拷贝=总授权流程、研究=目标等级）算好了总量，
        再乘 runs×parallels 会重复放大。

    数据源为 scoring_service.calculate_plan_metrics 返回的 materials。
    strict=False（默认）：失败返回空并记 log（预览/聚合等只读调用方，空值不破坏守恒）；
    strict=True：抛 `MaterialRequirementError`（启动闸门，禁止按零需求放行）。
    """
    from services.esi.char_config_resolver import resolve_char_config
    from services.industry.plan_job_kinds import is_science

    char_name = (plan.get("char_name") or "").strip()
    try:
        char_config = resolve_char_config(char_name=char_name) or {}
        metrics = _container().scoring_service().calculate_plan_metrics(plan, char_config)
    except Exception as exc:
        log.exception("计算计划 %s 材料需求失败", plan.get("id"))
        if strict:
            raise MaterialRequirementError(f"计划 {plan.get('id')} 材料需求计算失败") from exc
        return []
    if is_science(plan.get("activity")):
        per_cycle = metrics.get("materials", []) or []
        per_cycle_mult = 1
        uniform_parallel = False
    else:
        runs = max(int(plan.get("runs", 1)), 1)
        parallels = max(int(plan.get("parallels", 1)), 1)
        all_lines = metrics.get("materials_all_lines")
        if all_lines is None:
            per_cycle = metrics.get("materials", []) or []
            per_cycle_mult = runs * parallels
            uniform_parallel = parallels > 1
        else:
            per_cycle = all_lines
            per_cycle_mult = runs
            uniform_parallel = False
    reqs = []
    for m in per_cycle:
        if not m.get("type_id"):
            continue
        total_qty = m.get("total_qty")
        if total_qty is None:
            need = (m.get("qty") or 0) * per_cycle_mult
        elif uniform_parallel:
            need = math.ceil(total_qty / parallels - 1e-10) * parallels
        else:
            need = total_qty
        reqs.append(
            {
                "type_id": int(m["type_id"]),
                "name": m.get("name", ""),
                "need": round(need),
            }
        )
    return reqs


def _active_plans_for_material_check() -> list[dict]:
    """全量**活跃**计划行（`completed`/`done` 排除），供材料校验算「子线将产出」。

    为什么按需查一次而不是让每个调用方传：`check_materials` 的 5 个调用点形状各异
    （启动闸门 / 部分启动预览 / 状态列标注 / 产线小助手 5s 轮询），它们手里未必有全量行；
    读取 `group_number`/`source_mother_ids` 以隔离跨组无关子项的产出抵扣。
    已完工行排除：它们的产出早已入库，再算一次会重复计。
    """
    with _container().db.connect("user") as conn:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(production_plans)").fetchall()}
        extra_cols = []
        if "group_number" in cols:
            extra_cols.append("group_number")
        if "source_mother_ids" in cols:
            extra_cols.append("source_mother_ids")
        extra_sql = (", " + ", ".join(extra_cols)) if extra_cols else ""
        return [
            dict(r)
            for r in conn.execute(
                "SELECT status, sub_level, product_type_id, runs, parallels, "
                f"COALESCE(activity, 'manufacturing') AS activity{extra_sql} FROM production_plans "
                f"WHERE status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})",
                PLAN_TERMINAL_STATUSES,
            )
        ]


def _child_belongs_to_plan(child: dict, plan: dict | None) -> bool:
    """判断子项行是否归属目标母项（按 `source_mother_ids` / `group_number` 隔离）。

    ``plan`` 为空或子项/母项均未携带分组/母项引用时保持兼容放行；
    一旦母项具备 ``id`` 或 ``group_number`` 且子项携带归属信息，则严格排除跨组无关子项。
    """
    if not plan:
        return True
    plan_id = int(plan.get("id") or 0)
    plan_gid = int(plan.get("group_number") or plan.get("group_id") or 0)
    if plan_id <= 0 and plan_gid <= 0:
        return True
    raw_sources = str(child.get("source_mother_ids") or "").strip()
    sources = {int(tok) for tok in raw_sources.split(",") if tok.strip().isdigit()}
    child_gid = int(child.get("group_number") or child.get("group_id") or 0)
    if sources:
        if plan_id > 0 and plan_id in sources:
            return True
        if child_gid > 0 and plan_gid > 0 and child_gid == plan_gid:
            return True
        return False
    if child_gid > 0:
        if plan_gid > 0:
            return child_gid == plan_gid
        return False
    return True


def _pending_children_output_by_type(
    all_plans: list[dict],
    *,
    target_plan: dict | None = None,
) -> dict[int, int]:
    """子线将产出的成品数量 {type_id: 数量}（只算**未完成**且归属当前母项组的子项行）。

    口径 = `runs × parallels × 每轮产出`，与「整批产出」同一条公式（`services/char_capacity.py:3`）。
    `runs=0` 的行产 0；已完工（completed/done）的行**不计** —— 那时产出已入库，
    再算一次就是重复计。

    用途见 `check_materials(..., all_plans=...)`：母项对某个**自制中间件**的需求，
    如果同组子线已经排产去造它，就不该再算成「该去买的缺料」（用户报的
    「采购小助手说不用买、产线却提示子项材料不足」）。
    """
    from services.industry.bom_expander import _find_blueprint_for_product

    done = ("completed", "done")
    out: dict[int, int] = {}
    pending = [
        p
        for p in all_plans
        if int(p.get("child_level") or p.get("sub_level") or 0) > 0
        and (p.get("status") or "").lower() not in done
        and int(p.get("product_type_id") or 0)
        and _child_belongs_to_plan(p, target_plan)
    ]
    if not pending:
        return out
    with _container().db.connect("ref", "user", "bp") as conn:
        for p in pending:
            runs = max(int(p.get("runs") or 0), 0)
            parallels = max(int(p.get("parallels") or 1), 1)
            if runs <= 0:
                continue
            act = "reaction" if str(p.get("activity") or "").strip().lower() == "reaction" else "manufacturing"
            bp = _find_blueprint_for_product(conn, int(p["product_type_id"]), act)
            per_run = max(int(bp[1] or 1), 1) if bp else 1
            tid = int(p["product_type_id"])
            out[tid] = out.get(tid, 0) + runs * parallels * per_run
    return out


def check_materials(
    plan: dict,
    mat_hangar_id: int | None,
    *,
    stock: dict[int, int] | None = None,
    all_plans: list[dict] | dict[int, int] | None = None,
    strict: bool = False,
) -> list[dict]:
    """对照材料机库库存，返回 [{type_id, name, need, owned, missing}]。

    mat_hangar_id 为 None（未设置材料机库）时不校验，返回空列表。
    stock: 已取好的机库库存快照 {type_id: qty}；不传则自行查询。
      调用方（如产线小助手的 5s 轮询）可传同一份，避免每个计划重复查库。
    all_plans: 全量计划行（或**已算好的** `{type_id: 子线将产出}` 映射）。传了就把
      「子线将产出的自制件」算进可用量：母项对本组子项产物的需求，不该因为
      「仓库里现在没有」就报「缺料」——那部分由子线自己造，采购侧本来也不买它
      （`plan_aggregator.self_made_type_ids`）。
      **逐行循环调用时请传预算好的映射**（`_pending_children_output_by_type(rows)` 算一次），
      否则每行都会重查一次全库计划。不传 = 旧口径（只看机库），向后兼容。

    Returns 的每行额外带 `from_children`（子线将产出、已计入可用量的数量），
    供界面解释「为什么这条不缺」。
    strict: 透传 `material_requirements` —— True 时算不出需求抛 `MaterialRequirementError`
      （启动闸门用），False 时返回空列表（只读展示用）。
    """
    if not mat_hangar_id:
        return []
    from services.storage import inventory_manager

    reqs = material_requirements(plan, strict=strict)
    if stock is None:
        stock = inventory_manager.get_hangar_stock(mat_hangar_id)
    if isinstance(all_plans, dict):
        from_children = all_plans
    elif all_plans:
        from_children = _pending_children_output_by_type(all_plans, target_plan=plan)
    else:
        from_children = {}
    result = []
    for r in reqs:
        tid = int(r["type_id"])
        owned = int(stock.get(tid, 0))
        by_children = int(from_children.get(tid, 0))
        result.append(
            {
                **r,
                "owned": owned,
                "from_children": by_children,
                "missing": max(0, r["need"] - owned - by_children),
            }
        )
    return result


def get_plans_for_mat_hangar(mat_hangar_id: int) -> list[dict]:
    """列出以该机库为材料机库的活跃计划（`PLAN_TERMINAL_STATUSES` 排除）。

    供「材料覆盖率/缺口」视图聚合需求使用。
    """
    with _container().db.connect("user") as conn:
        cur = conn.execute(
            "SELECT * FROM production_plans WHERE mat_hangar_id = ? "
            f"AND status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)}) ORDER BY id",
            (mat_hangar_id, *PLAN_TERMINAL_STATUSES),
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row, strict=False)) for row in cur.fetchall()]


def aggregate_material_requirements(plans: list[dict], mat_hangar_id: int) -> list[dict]:
    """跨计划聚合材料需求：按 type_id 累加 need，对照材料机库库存算缺口。

    评分失败的计划跳过（material_requirements 已返回空）；名称统一用
    services.infra.name_resolver.resolve_item_name 解析（terminology 覆盖优先）。

    Returns:
        [{type_id, name, need, owned, missing}]，按 need 降序。
    """
    from services.infra.name_resolver import resolve_item_name
    from services.storage import inventory_manager

    agg: dict[int, dict] = {}
    for plan in plans:
        for r in material_requirements(plan):
            tid = int(r["type_id"])
            entry = agg.setdefault(tid, {"type_id": tid, "need": 0})
            entry["need"] += int(r.get("need") or 0)
    if not agg:
        return []
    stock = inventory_manager.get_hangar_stock(mat_hangar_id)
    with _container().db.connect("ref") as conn:
        for entry in agg.values():
            tid = entry["type_id"]
            entry["name"] = resolve_item_name(conn, tid)
            owned = int(stock.get(tid, 0))
            entry["owned"] = owned
            entry["missing"] = max(0, entry["need"] - owned)
    return sorted(agg.values(), key=lambda e: e["need"], reverse=True)


def deduct_materials(plan: dict, mat_hangar_id: int) -> list[dict]:
    """从材料机库逐个扣减，返回 [{type_id, name, need, owned, deducted, missing}]。"""
    from services.storage import inventory_manager

    stock = inventory_manager.get_hangar_stock(mat_hangar_id) if mat_hangar_id else {}
    result = []
    for r in material_requirements(plan):
        owned = int(stock.get(r["type_id"], 0))
        deducted = inventory_manager.deduct_item(mat_hangar_id, r["type_id"], r["need"])
        result.append({**r, "owned": owned, "deducted": deducted, "missing": max(0, r["need"] - owned)})
    return result


def _plan_status(plan_id: int) -> str:
    """计划的 DB 权威状态（小写）；行不存在返回空串。"""
    with _container().db.connect("user") as conn:
        row = conn.execute("SELECT status FROM production_plans WHERE id=?", (plan_id,)).fetchone()
    return str(row[0] or "").lower() if row else ""


def _has_pending_children(conn, plan: dict) -> bool:
    """计划是否还有未完成下级子项或孙项（母项查组内/共享子项，子项按 component_parent_type_id 查孙项）。"""
    level = int(plan.get("sub_level") or plan.get("child_level") or 0)
    gid = int(plan.get("group_number") or plan.get("group_id") or 0)
    pid = int(plan.get("id") or 0)
    if level > 0:
        ptid = int(plan.get("product_type_id") or 0)
        if ptid <= 0:
            return False
        ph = _placeholders(PLAN_UNFINISHED_STATUSES)
        if gid:
            row = conn.execute(
                "SELECT COUNT(*) FROM production_plans "
                f"WHERE sub_level>? AND component_parent_type_id=? AND status IN ({ph}) "
                "AND (group_number=? OR group_number=-1)",
                (level, ptid, *PLAN_UNFINISHED_STATUSES, gid),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) FROM production_plans "
                f"WHERE sub_level>? AND component_parent_type_id=? AND status IN ({ph})",
                (level, ptid, *PLAN_UNFINISHED_STATUSES),
            ).fetchone()
        return bool(row and row[0])
    if not gid and not pid:
        return False
    if gid:
        row = conn.execute(
            "SELECT COUNT(*) FROM production_plans WHERE group_number=? AND sub_level>0 "
            f"AND status IN ({_placeholders(PLAN_UNFINISHED_STATUSES)})",
            (gid, *PLAN_UNFINISHED_STATUSES),
        ).fetchone()
        if row and row[0]:
            return True
    if pid:
        try:
            rows = conn.execute(
                "SELECT source_mother_ids FROM production_plans WHERE sub_level>0 "
                f"AND COALESCE(source_mother_ids, '') != '' "
                f"AND status IN ({_placeholders(PLAN_UNFINISHED_STATUSES)})",
                (*PLAN_UNFINISHED_STATUSES,),
            ).fetchall()
            pid_str = str(pid)
            for (src,) in rows:
                tokens = {t.strip() for t in str(src or "").split(",") if t.strip()}
                if pid_str in tokens:
                    return True
        except Exception:
            log.debug("services/plan_start_gate.py:309 suppressed exception", exc_info=True)
    return False


def preview_partial_start(plan_id: int, lines: int, mat_hangar_id: int | None) -> dict:
    """拆行前预览「只启动 N 条」的材料缺口与蓝图短板。

    **必须按 N 条口径算**：直接用计划字典会按整条线数报缺口，用户看到虚高的缺料，
    或在确认框里被不存在的阻塞拦下。这里把 `parallels` 与 `line_levels` 一起截到 N 条。
    """
    with _container().db.connect("user") as conn:
        cur = conn.execute("SELECT * FROM production_plans WHERE id = ?", (int(plan_id),))
        row = cur.fetchone()
        fresh = dict(zip([d[0] for d in cur.description], row, strict=False)) if row else None
    if not fresh:
        return {"ok": False, "code": "no_id", "message": "计划不存在", "shortfalls": [], "bp_short": None}
    total = max(int(fresh.get("parallels") or 1), 1)
    lines = max(min(int(lines), total - 1), 1) if total > 1 else 0
    preview = {**fresh, "parallels": lines, "line_levels": list(fresh.get("line_levels") or [])[:lines]}
    if not mat_hangar_id or int(mat_hangar_id) <= 0:
        return {
            "ok": False,
            "code": "material_hangar_missing",
            "message": _MATERIAL_HANGAR_MISSING,
            "shortfalls": [],
            "bp_short": None,
        }
    shortfalls = [
        r
        for r in check_materials(preview, mat_hangar_id, all_plans=_active_plans_for_material_check())
        if (r.get("missing") or 0) > 0
    ]

    conn = _container().db.direct_connect("user")
    try:
        bound = list(fresh.get("bound_blueprint_ids") or [])
        existing = existing_blueprint_ids(conn, bound)
        keep = [b for b in bound if b in existing][:lines]
        plan_runs_val = max(int(fresh.get("runs") or 1), 1)
        runs_map = get_plan_runs_map(conn, plan_id, plan_runs_val)
        bp_short = (
            _binding_shortfall(
                conn,
                keep,
                lines,
                plan_runs_val,
                mat_hangar_id=mat_hangar_id,
                activity=str(fresh.get("activity") or ""),
                runs_map=runs_map,
            )
            if lines
            else None
        )
    finally:
        conn.close()
    return {"ok": True, "shortfalls": shortfalls, "bp_short": bp_short}
