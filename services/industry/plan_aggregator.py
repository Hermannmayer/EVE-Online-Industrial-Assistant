"""
计划聚合查询 — 为工业制造三张汇总表提供统一数据层

将 blueprint_dialog / materials_dialog / output_dialog 公用的
蓝图库存、材料库存、产出溢出计算提取到这里。

用法:
    from services.industry.plan_aggregator import (
        expand_blueprint_requirements,
        check_user_blueprints,
        check_inventory,
        calculate_output_with_overflow,
    )

    with get_container().db.connect("user", "ref", "bp", "mkt") as conn:
        plans = ...  # list[dict]
        bps = expand_blueprint_requirements(conn, plans)
        bp_inv = check_user_blueprints(conn, set(bps.keys()))
"""

from __future__ import annotations

import json
from typing import Any

from core.logger import log
from core.sql_utils import chunked, in_placeholders
from domain.bom import walk_bom
from domain.formulas import calc_material_for_runs
from domain.research import (
    ACTIVITY_COPYING,
    ACTIVITY_INVENTION,
    ACTIVITY_RESEARCH_ME,
    ACTIVITY_RESEARCH_TE,
)
from services.industry.plan_job_kinds import (
    ACTIVITY_MANUFACTURING,
    ACTIVITY_REACTION,
    is_science,
    normalize,
)
from services.infra.item_kind import blueprint_type_ids
from services.infra.name_resolver import resolve_item_name
from services.infra.terminology import term
from services.storage.blueprint_reader import SqliteBlueprintReader, get_blueprint_products

# ════════════════════════════════════════════════════════════════
#  内部辅助
# ════════════════════════════════════════════════════════════════


def _resolve_name(conn, type_id: int) -> str:
    """委托给 name_resolver（有 terminology 覆盖兜底）"""
    return resolve_item_name(conn, type_id)


def _resolve_bp_name(conn, bp_type_id: int) -> str:
    """查出蓝图名称（优先从 item 表）"""
    # 有些蓝图在 item 表有独立条目，若无则用对应的产物名
    name = _resolve_name(conn, bp_type_id)
    # 如果查到的是 type_id 本身（无中文名），尝试用蓝图产物名
    if name == str(bp_type_id):
        prod = conn.execute(
            "SELECT product_type_id FROM blueprint_products "
            "WHERE blueprint_type_id = ? AND activity IN ('manufacturing', 'reaction') LIMIT 1",
            (bp_type_id,),
        ).fetchone()
        if prod:
            name = _resolve_name(conn, prod[0])
    return name


def _get_per_run_output(conn, bp_type_id: int, activity: str = ACTIVITY_MANUFACTURING) -> int:
    """获取蓝图每次作业的产出数量（默认制造；反应产物的产出挂在 `activity='reaction'` 行上）"""
    row = conn.execute(
        "SELECT quantity FROM blueprint_products WHERE blueprint_type_id = ? AND activity = ? LIMIT 1",
        (bp_type_id, activity),
    ).fetchone()
    return row[0] if row and row[0] else 1


# ════════════════════════════════════════════════════════════════
#  1. 蓝图需求展开
# ════════════════════════════════════════════════════════════════


#: 「用途/来源」列文案模板（`{act}` 由术语中心填）。制造/反应行共用同一列。
_SOURCE_TPL = {
    ACTIVITY_COPYING: "被{act}蓝图",  # 被拷贝蓝图
    ACTIVITY_INVENTION: "{act}输入",  # 发明输入
}
#: ME/TE 研究行：模板里的活动词取术语中心的聚合键 `research`（"研究"），
#: 不是 `researching_material_efficiency` 那个长名（否则成「被材料效率研究蓝图」）。
_RESEARCH_SOURCE_TPL = "被{act}蓝图"  # 被研究蓝图


def _source_label(activity: str | None) -> str:
    """「用途/来源」列文案 —— 这张蓝图在本计划里是干什么用的。

    活动中文名一律走术语中心（铁律：不硬编码活动名），模板只加前后缀。
    """
    act = normalize(activity)
    tpl = _SOURCE_TPL.get(act)
    if tpl:
        return tpl.format(act=term.activity(act))
    if act in (ACTIVITY_RESEARCH_ME, ACTIVITY_RESEARCH_TE):
        return _RESEARCH_SOURCE_TPL.format(act=term.activity("research"))
    return f"{term.activity(act)}蓝图"  # 制造蓝图 / 反应蓝图


def _bound_blueprint_type(conn, plan: dict) -> int | None:
    """计划绑定的那张库存蓝图的 **blueprint_type_id**（未绑定/取不到 → None）。

    绑定口径与 `inventory_manager.get_blueprint_status_map` 第三条完全一致：
    `COALESCE(plan_blueprint_bindings.blueprint_id, production_plans.assigned_blueprint_id)`
    指向的是 `user_blueprints.id`——**行 id，不是蓝图 type_id**，必须再查一次
    `user_blueprints.blueprint_type_id`；拿行 id 当 type_id 会查到完全不相关的蓝图。
    一张计划绑了多份时取行 id 最小的那份（拷贝/研究按规则只能绑一张 BPO）。
    """
    plan_id = plan.get("id")
    if not plan_id:
        return None
    row = conn.execute(
        "SELECT ub.blueprint_type_id FROM user_blueprints ub "
        "WHERE ub.id = ("
        "  SELECT COALESCE(b.blueprint_id, pp.assigned_blueprint_id) "
        "  FROM production_plans pp "
        "  LEFT JOIN plan_blueprint_bindings b ON b.plan_id = pp.id "
        "  WHERE pp.id = ? ORDER BY b.blueprint_id LIMIT 1)",
        (int(plan_id),),
    ).fetchone()
    return int(row[0]) if row and row[0] else None


def plan_input_blueprint_type_id(conn, plan: dict) -> int | None:
    """本计划要绑的那张**输入蓝图** type_id（活动契约的取数实现；反查不到 → None）。

    与 `_science_input_blueprint` 的分工：那个只答科研行，本函数把制造/反应一起答了，
    供「绑定库存蓝图」弹窗与自动绑定共用 —— 两处若各写一份，就会出现
    「弹窗说缺 T1 拷贝、自动绑定却去绑产物那张拷贝」这种自相矛盾。

    - 制造 / 反应 → 计划里存了 `blueprint_type_id` 就用它，否则按产物反查对应活动的蓝图
      （制造/反应行的这一列常常是 NULL，产物反查才是常态）；
    - 科研（拷贝/发明/研究）→ `_science_input_blueprint`（拷贝/研究 = 被操作那张；
      **发明 = 由产物那张 T2 反查出的 T1**，发明作业跑在 T1 上）。
    """
    pid = int(plan.get("product_type_id") or 0)
    act = normalize(plan.get("activity"))
    if is_science(act):
        return _science_input_blueprint(conn, plan, pid) if pid else None
    stored = int(plan.get("blueprint_type_id") or 0)
    if stored:
        return stored
    if not pid:
        return None
    row = get_blueprint_products(conn, pid, act)
    return row[0] if row else None


def _science_input_blueprint(conn, plan: dict, pid: int) -> int | None:
    """科研行真正要消耗的那张蓝图 type_id（反查不到 → None，不编造）。

    语义真源见 `services.industry.plan_job_kinds`：
    - copying       → 计划绑定的那张 BPO（`_bound_blueprint_type`，与蓝图库状态列同一口径）；
                      未绑定（老行 / 自动绑定失败）时回退 `product_type_id` —— 拷贝行的
                      `product_type_id` 就是「产出的 BPC 代表的蓝图」，即被拷贝的那张
    - invention     → T1 输入（`research_plans.resolve_invention_source`，与蓝图库右键
                      「加入发明规划」同一条口径）。**入参是发明产物那张蓝图**（T2/T3），
                      传 T1 会查不到它
    - researching_* → 被研究的那张 BPO 本身（`product_type_id`）
    """
    act = normalize(plan.get("activity"))
    if act == ACTIVITY_INVENTION:
        from services.industry.research_plans import resolve_invention_source

        src = resolve_invention_source(conn, pid)
        return int(src["t1_blueprint_type_id"]) if src else None
    if act == ACTIVITY_COPYING:
        return _bound_blueprint_type(conn, plan) or pid
    return pid  # researching_*（调用方只在 is_science 时进来）


def _science_needed_runs(plan: dict, activity: str) -> int:
    """科研行的「所需流程数」（缺列按制造行同一套 defaults 兜 1，不编造不存在的量）。

    - copying       = `parallels`（产出份数 = 拷贝作业数）。BPO 本身不限流程，
                      表里那一行的「可用流程数」仍显示「无限」，这列读的是要跑几份
    - invention     = `runs × parallels`（总尝试次数，每个 T1 BPC 流程 = 一次尝试）
    - researching_* = 1（只需要被研究的那张 BPO 本身；等级是目标，不是流程数）
    """
    if activity == ACTIVITY_COPYING:
        return max(int(plan.get("parallels", 1) or 1), 1)
    if activity == ACTIVITY_INVENTION:
        return max(int(plan.get("runs", 1) or 1), 1) * max(int(plan.get("parallels", 1) or 1), 1)
    return 1


def _add_source(entry: dict, label: str) -> None:
    """同一张蓝图被多条计划以不同用途需要时并起用途标签（同一用途不重复）。"""
    old = str(entry.get("source") or "")
    if label not in old:
        entry["source"] = f"{old}、{label}" if old else label


def _invention_input_suffix(conn, activity: str, bp_tid: int) -> str:
    """发明输入**不是蓝图**时补的括注 —— T3 发明的输入是古遗物，不是 T1 蓝图。

    这类输入在 `user_blueprints` 里永远查不到，表格会照实显示红色「缺少」
    （用户就该看到「这件东西没有」）；不括注的话会被读成「缺一张蓝图」。
    是不是蓝图走 `item_kind.blueprint_type_ids` —— 全仓唯一的蓝图判定口径
    （group 名后缀谓词，不依赖老库里可能为 NULL 的 `item.category_id`）。
    """
    if activity != ACTIVITY_INVENTION:
        return ""
    return "" if blueprint_type_ids(conn, [bp_tid]) else "（遗物）"


def expand_blueprint_requirements(
    conn,
    plans: list[dict],
    *,
    me_level: int = 0,
) -> dict[int, dict[str, Any]]:
    """收集每个生产计划**真正要消耗的那张蓝图**（不递归展开 BOM 子项）。

    完整说明见 docs/dev/module-notes.md 的 services/plan_aggregator.py :: expand_blueprint_requirements 一节。
    """
    needed: dict[int, dict[str, Any]] = {}

    for plan in plans:
        pid = plan.get("product_type_id")
        if not pid:
            continue
        activity = normalize(plan.get("activity"))

        if is_science(activity):
            src_bp = _science_input_blueprint(conn, plan, int(pid))
            if src_bp is None:
                log.warning("计划 %s 的 %s 输入蓝图反查不到，所需蓝图表跳过该行", plan.get("id"), activity)
                continue
            label = f"{_source_label(activity)}{_invention_input_suffix(conn, activity, src_bp)}"
            entry = needed.get(src_bp)
            if entry is None:
                needed[src_bp] = {
                    "name": _resolve_bp_name(conn, src_bp),
                    "needed_runs": _science_needed_runs(plan, activity),
                    "source": label,
                }
            else:
                entry["needed_runs"] = int(entry.get("needed_runs") or 0) + _science_needed_runs(plan, activity)
                _add_source(entry, label)
            continue

        runs = plan.get("runs", 1) or 1
        parallels = plan.get("parallels", 1) or 1
        total_qty = runs * parallels

        # 直接查该产品的蓝图（不递归材料）。
        # **反应产物的蓝图挂在 `activity='reaction'` 上**，没有 manufacturing 行 ——
        # 只认 'manufacturing' 会让反应计划整行静默丢失（与发明/拷贝同一个坑）。
        # 统一入口负责排除 CCP 测试蓝图（碳化钨 16672 同时挂测试蓝图 45732 与真实 46207）。
        # 该产物若只有测试蓝图（如 26842），**照样返回它** —— 整批排除会让界面凭空少掉配方。
        bp_row = get_blueprint_products(
            conn, pid, activity if activity == ACTIVITY_REACTION else ACTIVITY_MANUFACTURING
        )
        if not bp_row:
            continue  # 该产品无制造/反应蓝图（不应发生，创建计划时已校验）

        bp_tid = bp_row[0]
        # 单轮产出也按同一个活动取：反应蓝图在 reaction 行上（拿 manufacturing 会兜成 1，
        # 「所需流程数」直接虚高 N 倍）
        # plan.runs * plan.parallels 已是蓝图激活总流程数，不应再除以单轮产出 per_run
        activations = int(total_qty)

        if bp_tid in needed:
            needed[bp_tid]["needed_runs"] += activations
            _add_source(needed[bp_tid], _source_label(activity))
        else:
            name = _resolve_bp_name(conn, bp_tid)
            needed[bp_tid] = {
                "name": name,
                "needed_runs": activations,
                "source": _source_label(activity),
            }

    return needed


# ════════════════════════════════════════════════════════════════
#  3. 用户蓝图库存查询
# ════════════════════════════════════════════════════════════════


def check_user_blueprints(
    conn,
    bp_type_ids: set[int],
) -> dict[int, dict[str, Any]]:
    """查询用户蓝图库存，返回每个 blueprint_type_id 的拥有情况。

    BPO (is_bpo=1) 视为无限流程数，available_runs 设为极大值。

    Args:
        conn: 已 ATTACH user/ref/bp/mkt 的数据库连接
        bp_type_ids: 要查询的蓝图 type_id 集合

    Returns:
        {blueprint_type_id: {
            "count": int,       # BPO 数量（可用作指标）
            "total_runs": int,  # 总可用流程数（BPO=999999）
            "is_bpo": bool,
            "best_me": int,
            "best_te": int,
            "available_runs": float,  # BPO 视为 INF
        }}
    """
    if not bp_type_ids:
        return {}

    rows = []
    for batch in chunked(bp_type_ids):
        placeholders = in_placeholders(len(batch))
        rows.extend(
            conn.execute(
                f"""
                SELECT blueprint_type_id,
                       SUM(quantity),
                       MAX(CASE WHEN is_bpo = 1 THEN 1 ELSE 0 END),
                       MAX(me_level),
                       MAX(te_level),
                       SUM(CASE WHEN is_bpo = 0 THEN quantity * runs ELSE 0 END),
                       SUM(CASE WHEN is_bpo = 1 THEN quantity ELSE 0 END)
                FROM user_blueprints
                WHERE blueprint_type_id IN ({placeholders})
                GROUP BY blueprint_type_id
                """,
                batch,
            ).fetchall()
        )

    result: dict[int, dict[str, Any]] = {}
    for (
        bp_tid,
        total_count,
        has_bpo,
        best_me,
        best_te,
        bpc_runs_total,
        bpo_count,
    ) in rows:
        has_bpo_flag = bool(has_bpo)
        bpo_count = bpo_count or 0
        bpc_runs_total = bpc_runs_total or 0

        # BPO 视为无限流程
        if has_bpo_flag:
            available = float("inf")
        else:
            available = float(bpc_runs_total)

        result[bp_tid] = {
            "count": total_count or 0,
            "total_runs": bpc_runs_total,
            "is_bpo": has_bpo_flag,
            "best_me": best_me or 0,
            "best_te": best_te or 0,
            "bpo_count": bpo_count,
            "available_runs": available,
        }

    # 未拥有的也填入默认值
    for bp_tid in bp_type_ids:
        if bp_tid not in result:
            result[bp_tid] = {
                "count": 0,
                "total_runs": 0,
                "is_bpo": False,
                "best_me": 0,
                "best_te": 0,
                "bpo_count": 0,
                "available_runs": 0.0,
            }

    return result


# ════════════════════════════════════════════════════════════════
#  4. 库存查询
# ════════════════════════════════════════════════════════════════


def check_inventory(
    conn,
    type_ids: set[int],
) -> dict[int, int]:
    """查询用户库存（所有机库合计），返回 {type_id: total_quantity}"""
    if not type_ids:
        return {}

    rows = []
    for batch in chunked(type_ids):
        placeholders = in_placeholders(len(batch))
        rows.extend(
            conn.execute(
                f"""
                SELECT type_id, SUM(quantity)
                FROM inventory_items
                WHERE type_id IN ({placeholders})
                GROUP BY type_id
                """,
                batch,
            ).fetchall()
        )

    return {r[0]: r[1] or 0 for r in rows}


# ════════════════════════════════════════════════════════════════
#  5. 市场价格批量查询
# ════════════════════════════════════════════════════════════════


def get_market_prices(
    conn,
    type_ids: set[int],
    region_id: int = 10000002,
) -> dict[int, dict[str, float]]:
    """批量查询市场价，返回 {type_id: {"sell": float, "buy": float, "avg": float}}"""
    if not type_ids:
        return {}

    rows = []
    for batch in chunked(type_ids):
        placeholders = in_placeholders(len(batch))
        rows.extend(
            conn.execute(
                f"""
                SELECT type_id, sell_price, buy_price
                FROM market_prices
                WHERE type_id IN ({placeholders}) AND region_id = ?
                """,
                (*batch, region_id),
            ).fetchall()
        )

    result: dict[int, dict[str, float]] = {}
    for tid, sell, buy in rows:
        result[tid] = {
            "sell": sell or 0.0,
            "buy": buy or 0.0,
        }
    return result


# ════════════════════════════════════════════════════════════════
#  6. 产出 + 溢出计算
# ════════════════════════════════════════════════════════════════


def calculate_output_with_overflow(
    conn,
    plans: list[dict],
    *,
    me_level: int = 0,
    max_depth: int = 4,
    region_id: int = 10000002,
) -> list[dict[str, Any]]:
    """计算所有计划的产出数据，含中间产品的 batch 溢出信息。

    Args:
        conn: 已 ATTACH user/ref/bp/mkt 的数据库连接
        plans: 计划列表（需含 product_type_id, runs, parallels, material_cost 等）
        me_level: 默认材料等级
        max_depth: 递归深度上限

    Returns:
        每个计划一项，含产出值、利润、溢出明细
    """
    # 批量查市场价格
    all_type_ids: set[int] = set()
    for plan in plans:
        all_type_ids.add(plan.get("product_type_id", 0))
    prices = get_market_prices(conn, all_type_ids, region_id)

    # 只有**真的会被自制**的中间件才谈得上「溢出」——即这批计划里存在指向它的子项产线
    # （sub_level/child_level > 0）。纯采购的件按定义买多少用多少，永远不溢出。
    #
    # 回归背景（2026-09-28，用户报告）：原先只看 SDE —— 只要 `blueprint_products` 里
    # 这件东西有制造蓝图，就按 `ceil(需求/单次产出)` 假装你会自己跑，于是**全部直接采购**
    # 的计划也报溢出（实测 R.A.M.-装甲/船体科技「溢出 62 个」、R.A.M.-能源科技「91 个」），
    # 而用户根本没造过。列名又正好叫「材料溢出」，必然被读成 bug。
    self_made = self_made_type_ids(plans)

    results: list[dict[str, Any]] = []

    for plan in plans:
        pid = plan.get("product_type_id")
        assert pid is not None, "product_type_id required"
        runs = plan.get("runs", 1) or 1
        parallels = plan.get("parallels", 1) or 1
        me = plan.get("me_level", me_level) or me_level
        activity = normalize(plan.get("activity"))
        per_run = 1
        if not is_science(activity):
            act = activity if activity == ACTIVITY_REACTION else ACTIVITY_MANUFACTURING
            bp_row = get_blueprint_products(conn, pid, act)
            if bp_row and bp_row[1]:
                per_run = max(int(bp_row[1]), 1)
        total_qty = runs * parallels * per_run
        mat_cost = plan.get("material_cost", 0) or 0
        profit = plan.get("profit", 0) or 0
        name = plan.get("product_name", _resolve_name(conn, pid) if pid else "?")

        # 计划层面
        plan_price = prices.get(pid, {}).get("sell", 0.0)
        plan_value = plan_price * total_qty
        status = plan.get("status", "pending")

        # 递归 BOM 查找中间产品溢出（全局 seen：共享中间产品只计一次）
        overflow_details: list[dict] = []
        reader = SqliteBlueprintReader(conn)
        for step in walk_bom(reader, pid, total_qty, me_level=me, max_depth=max_depth, seen_mode="global"):
            if step.blueprint is None:
                continue  # 叶子（无蓝图 / 环 / 深度封顶）→ 无溢出
            if step.type_id not in self_made:
                continue  # 没有子项产线 → 这件是买来的，不判溢出
            per_run_out = step.blueprint[1]
            overflow = step.runs * per_run_out - step.qty
            if overflow > 0:
                overflow_details.append(
                    {
                        "type_id": step.type_id,
                        "name": _resolve_name(conn, step.type_id),
                        "needed": step.qty,
                        "per_run": per_run_out,
                        "runs": step.runs,
                        "produced": step.runs * per_run_out,
                        "overflow": overflow,
                    }
                )
        overflow_text = _format_overflow(overflow_details)

        results.append(
            {
                "plan_name": name,
                "product_type_id": pid,
                "total_qty": total_qty,
                "plan_value": plan_value,
                "material_cost": mat_cost,
                "profit": profit,
                "margin_pct": plan.get("margin", 0) or 0,
                "sub_level": int(plan.get("sub_level") or plan.get("child_level") or 0),
                "activity": activity,
                "is_science": bool(is_science(activity)),
                "sell_price": plan_price,
                "status": status,
                "overflow_details": overflow_details,
                "overflow_text": overflow_text,
                "has_overflow": len(overflow_details) > 0,
            }
        )

    return results


def _format_overflow(details: list[dict]) -> str:
    """格式化溢出信息为短文本"""
    if not details:
        return "—"
    parts = []
    for d in details[:3]:  # 最多显示 3 条
        parts.append(f"{d['name']}溢出{d['overflow']}个")
    if len(details) > 3:
        parts.append(f"…等{len(details)}项")
    return ", ".join(parts)


# ════════════════════════════════════════════════════════════════
#  7. 备料采购聚合（新加入产线自动勾选 → 待采购金额/体积）
# ════════════════════════════════════════════════════════════════


def _pick_price(price_map: dict[str, float], price_type: str) -> float:
    """按价格类型取价；缺省回退另一个来源，均无数据返回 0.0"""
    if price_type == "buy":
        val = price_map.get("buy", 0.0) or 0.0
        return val if val else price_map.get("sell", 0.0) or 0.0
    val = price_map.get("sell", 0.0) or 0.0
    return val if val else price_map.get("buy", 0.0) or 0.0


def _spread(price_map: dict[str, float], qty: float) -> float | None:
    """(卖价 − 买价) × 数量 —— 同一 hub 的挂单价差，按采购量换算成金额。任一侧没有挂单 → `None`。

    乘 `qty` 而不是给单价差：这一列在表里与「总价」并排，读的是「这单料在卖买两边差多少钱」。
    给单价差（如 15,888.00）会被读成单价，和旁边 2,394 × 17,490 的总价对不上。

    `None` 而不是 0：单边挂单时「差价」根本算不出来，给 0 会被读成「卖买同价」。
    显示与复制两侧都把 `None` 处理成空/`-`，别让它落到数字分支上。

    **不吃 `price_mult`**：倍率是「跨区运费/溢价」的模拟，而价差是市场事实本身。
    采购小助手本来也不接受倍率参数（它有自己的 Hub/价格类型控件，见 `docs/dev/flows.md`
    的口径分叉说明）。
    """
    sell = float(price_map.get("sell") or 0.0)
    buy = float(price_map.get("buy") or 0.0)
    if sell <= 0 or buy <= 0:
        return None
    return (sell - buy) * qty


def self_made_type_ids(plans: list[dict]) -> set[int]:
    """会被「自制」覆盖的产物 id：**未完工的子项产线**的产物。

    这些件不用买 —— 它们由自己的子项产线造，买的是子线自己的原材料（子线计划本身也在这份
    统计里）。

    ⚠️ **必须传全量计划，不能传「备料中」那一份**。调用方为了口径统一会把计划筛成
    `materials_ready && pending`（ready/running 的材料已扣库存，计入会虚高），而子项产线
    往往**正在生产中** —— 拿筛过的列表算，子线就「不存在」了，它的产物会被当成待采购再买一遍。
    用户报的「电磁发生器已在生产、采购却仍报缺 2504」就是这么来的：母项待生产、子线生产中。

    完工（completed/done）的不算：那时产出已入库，母项需求按库存扣即可（若产出落在别的
    机库、扣不到，就会如实报缺 —— 比「一律不买」更安全）。
    """
    return {
        int(p["product_type_id"])
        for p in plans
        if p.get("product_type_id")
        and int(p.get("child_level") or p.get("sub_level") or 0) > 0
        and (p.get("status") or "").lower() not in ("completed", "done")
    }


def _plan_total_runs(plan: dict) -> int:
    """计划的**字面**总作业数 = `runs × parallels`；`runs=0` 就是 0，不兜成 1。

    `runs=0` 的产线消耗 0 材料、产出 0 产品，不该往待采购里塞任何需求。
    以前三处各自写 `or 1`，这种计划被当成「1 轮 × 并行数」算料 —— 报出一份没人消耗的
    需求，与计划表的「库存够」自相矛盾（用户报的「提示采购 7000 万、界面却显示已满足」）。
    `parallels` 缺省仍是 1（并行数没有「0 台」这种状态）。
    """
    return max(int(plan.get("runs") or 0), 0) * max(int(plan.get("parallels") or 1), 1)


def _manufacturing_need(
    qty: int,
    wastefactor: int,
    me_level: int,
    runs: int,
    parallels: int,
    structure_mat_saving: float = 1.0,
) -> int:
    """一条制造配方的采购/校验需求 = **逐线各自整批取整再求和**。

    每条并行线在 EVE 里是**独立作业**（一条线一张蓝图），取整只作用于单个作业：
    `Σ_i ceil(qty × runs × (100-ME)/100 × 减免)`；均匀线时即
    ``ceil(qty × runs × …) × parallels``。

    不能把 `runs × parallels` 当成**一个作业**整批取整 —— 那会抹掉每条线各自的尾数、
    **少要货**（实测计划 477「咒逐级」runs=1/parallels=6/ME3：聚变推进器整批 175、
    逐线 30×6=180；按 175 采购后逐条启动，第 6 条误报缺 5（25/30）。同一批受影响的
    还有 线性护盾 88→90、纳米电子 961→966、超立方 350→354）。
    """
    return calc_material_for_runs(qty, wastefactor, me_level, max(1, int(runs)), structure_mat_saving) * max(
        1, int(parallels)
    )


def _science_material_requirements(plan: dict) -> list[dict]:
    """科研计划要买的材料（数据核心 / 解码器 / 拷贝与研究的耗材）[{type_id, name, need}]。

    走 `plan_execution.material_requirements`（= 启动校验 `check_materials` 的同一路径）——
    科研分支的量在那里已按**作业次数**算好（发明=总尝试次数 ×（数据核心 + 解码器）），
    本函数不重算，采购清单与启动闸门因此不会分叉。

    以前采购聚合对科研行整行跳过，于是「计划表报材料不足（缺数据核心/解码器），
    采购小助手却一份都不要」（用户 2026-10-06 报）。
    """
    from services.industry.plan_execution import material_requirements

    return material_requirements(plan)


def _cache_item_meta(conn, mid: int, names: dict, volumes: dict, zh_en: dict) -> None:
    """补一份该材料的名称/体积缓存（制造、科研、强制启动缺口三条取料分支共用）。

    三处原先各抄一遍同样四行；抄错一处就是「采购表里那一格没名字 / 体积算 0」。
    """
    if mid in zh_en:
        return
    r = conn.execute("SELECT zh_name, en_name, volume FROM item WHERE type_id=?", (mid,)).fetchone()
    zh_en[mid] = (r[0], r[1]) if r else (None, None)
    names[mid] = _resolve_name(conn, mid)
    volumes[mid] = float(r[2]) if r and r[2] else 0.0


def _direct_recipe_materials(conn, pid: int, activity: str | None) -> tuple[str, list[tuple[int, int, int]]]:
    """查询制造/反应计划的直接配方材料，返回 (规范化活动名, [(material_type_id, qty, wastefactor)])。"""
    act = ACTIVITY_REACTION if normalize(activity) == ACTIVITY_REACTION else ACTIVITY_MANUFACTURING
    bp = get_blueprint_products(conn, pid, act)
    if not bp:
        return act, []
    mats = conn.execute(
        "SELECT material_type_id, quantity, COALESCE(wastefactor,10) FROM blueprint_materials "
        "WHERE blueprint_type_id=? AND activity=?",
        (bp[0], act),
    ).fetchall()
    return act, mats


def aggregate_procurement(
    conn,
    plans: list[dict],
    *,
    hangar_id: int | None = None,
    default_hangar_id: int | None = None,
    region_id: int = 10000002,
    price_type: str = "sell",
    price_mult: float = 1.0,
    self_made: set[int] | None = None,
) -> tuple[list[dict], float, float]:
    """聚合「备料中」计划的待采购材料并扣库存 → (rows, total_cost, total_volume)。

    完整说明见 docs/dev/module-notes.md 的 services/plan_aggregator.py :: aggregate_procurement 一节。
    """
    from services.infra.ui_text import text as t

    mult = float(price_mult or 1.0)
    if mult <= 0:
        mult = 1.0

    # 1. 每个计划取直接材料；由子项产线自制的组件排除（其原材料由子线计划计入）。
    #    未拆解的组件 / 子线被删后 → 回到待采购。
    sub_prod_ids = self_made_type_ids(plans) if self_made is None else {int(t) for t in self_made}
    group_need: dict[int | None, dict[int, float]] = {}
    names: dict[int, str] = {}
    volumes: dict[int, float] = {}
    zh_en: dict[int, tuple[str | None, str | None]] = {}
    for plan in plans:
        status_l = str(plan.get("status") or "").lower()
        if status_l in ("in_progress", "running", "ready", "completed", "done"):
            continue
        pid = plan.get("product_type_id")
        if not pid:
            continue
        gid = hangar_id if hangar_id is not None else (plan.get("mat_hangar_id") or default_hangar_id)
        bucket = group_need.setdefault(gid, {})
        # 科研行（拷贝/发明/研究）的材料口径与制造不同：量已由评分按作业次数算好
        # （发明 = 总尝试次数 ×（数据核心 + 解码器）、拷贝 = 总授权流程、研究 = 目标等级），
        # 再乘 runs×parallels 会重复放大 —— 走 plan_execution.material_requirements
        # （启动校验 check_materials 的同一路径），采购清单与启动闸门永不分叉。
        if is_science(plan.get("activity")):
            if _plan_total_runs(plan) <= 0:
                continue  # 0 轮 = 0 作业、0 材料：不往待采购里塞需求
            for req in _science_material_requirements(plan):
                mid = int(req["type_id"])
                need = float(req.get("need") or 0)
                if need <= 0:
                    continue
                bucket[mid] = bucket.get(mid, 0.0) + need
                _cache_item_meta(conn, mid, names, volumes, zh_en)
            continue
        total_runs = _plan_total_runs(plan)
        if total_runs <= 0:
            continue  # 0 轮 = 0 材料、0 产出：这条产线不贡献任何需求
        me = int(plan.get("me_level") or 0)
        runs = max(int(plan.get("runs") or 0), 0)
        parallels = max(int(plan.get("parallels") or 1), 1)
        act, mats = _direct_recipe_materials(conn, pid, plan.get("activity"))
        if not mats:
            continue
        eff_me = 0 if act == ACTIVITY_REACTION else me
        for mid, qty, wf in mats:
            if mid in sub_prod_ids:
                continue  # 自制组件：由子项产线覆盖，买其原材料（子线计划已计入）
            # 逐线（逐作业）取整再求和：与启动闸门 `material_requirements` 同口径
            need = _manufacturing_need(qty, wf, eff_me, runs, parallels)
            bucket[mid] = bucket.get(mid, 0.0) + float(need)
            _cache_item_meta(conn, mid, names, volumes, zh_en)

    # 1b. 合并强制启动计划的材料缺口计入需求（计入该计划所在机库；不排除子项自制件，与旧口径一致）
    for plan in plans:
        raw = plan.get("material_short") or ""
        if not raw:
            continue
        if _plan_total_runs(plan) <= 0:
            continue  # 0 轮的产线根本没在启动，它的缺口不是要买的东西
        try:
            short = json.loads(raw)
        except Exception:
            # 吞的是 material_short JSON 损坏：跳过该行，不阻断整批采购聚合
            log.warning("采购缺口 JSON 解析失败，跳过该计划 id=%s", plan.get("id"), exc_info=True)
            continue
        gid = hangar_id if hangar_id is not None else (plan.get("mat_hangar_id") or default_hangar_id)
        bucket = group_need.setdefault(gid, {})
        for mid_str, missing in short.items():
            try:
                mid = int(mid_str)
            except (TypeError, ValueError):
                continue
            bucket[mid] = bucket.get(mid, 0.0) + float(missing)
            _cache_item_meta(conn, mid, names, volumes, zh_en)

    # 2. 每个出现过的机库各查一次库存（同机库跨计划合并后统一扣减）
    inv_by_hangar: dict[int | None, dict[int, float]] = {}
    for gid in group_need:
        if gid is None:
            continue
        rows = conn.execute(
            "SELECT type_id, SUM(quantity) FROM inventory_items WHERE hangar_id = ? GROUP BY type_id",
            (gid,),
        ).fetchall()
        inv_by_hangar[gid] = {r[0]: r[1] or 0 for r in rows}

    # 3. 跨计划合并 need / owned / to_buy
    need_map: dict[int, float] = {}
    owned_map: dict[int, float] = {}
    to_buy_map: dict[int, float] = {}
    for gid, bucket in group_need.items():
        inv = inv_by_hangar.get(gid, {})
        for tid, need_amt in bucket.items():
            owned = inv.get(tid, 0)
            to_buy = max(0, need_amt - owned)
            need_map[tid] = need_map.get(tid, 0.0) + need_amt
            owned_map[tid] = owned_map.get(tid, 0.0) + owned
            to_buy_map[tid] = to_buy_map.get(tid, 0.0) + to_buy

    # 4. 批量市场价与分级采购方向
    from services.infra import user_settings
    from services.market import tiered_pricing

    prices = get_market_prices(conn, set(to_buy_map), region_id=region_id)
    tiers: dict[int, dict] = {}
    if to_buy_map:
        ids = sorted({int(t) for t in to_buy_map if t})
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(item)").fetchall()}
        has_cat = "category_id" in cols
        has_grp = "group_id" in cols
        has_gname = "zh_group_name" in cols
        has_vol = "volume" in cols
        has_en = "en_name" in cols
        select_expr = (
            f"type_id, zh_name, "
            f"{'en_name' if has_en else 'NULL'}, "
            f"{'category_id' if has_cat else '0'}, "
            f"{'group_id' if has_grp else '0'}, "
            f"{'zh_group_name' if has_gname else 'NULL'}, "
            f"{'volume' if has_vol else '0'}"
        )
        for i in range(0, len(ids), 500):
            chunk = ids[i : i + 500]
            ph = ",".join("?" for _ in chunk)
            for tid, zh_n, en_n, cid, gid, gname, vol_v in conn.execute(
                f"SELECT {select_expr} FROM item WHERE type_id IN ({ph})",
                chunk,
            ).fetchall():
                dft_dir, tier_lbl = tiered_pricing.classify_default_order_type(cid, gid)
                tiers[int(tid)] = {
                    "type_id": int(tid),
                    "name": str(zh_n or en_n or tid),
                    "category_id": int(cid or 0),
                    "group_id": int(gid or 0),
                    "group_name": str(gname or ""),
                    "volume": float(vol_v or 0.0),
                    "default_order_type": dft_dir,
                    "tier_label": tier_lbl,
                }
    overrides = user_settings.get_material_price_overrides()
    liq_map: dict[int, dict] = {}
    if to_buy_map and price_type == "tiered":
        ids = sorted({int(t) for t in to_buy_map if t})
        try:
            tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "market_prices" in tables:
                mp_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(market_prices)").fetchall()}
                if "sell_volume" in mp_cols:
                    for i in range(0, len(ids), 500):
                        chunk = ids[i : i + 500]
                        ph = ",".join("?" for _ in chunk)
                        for tid_r, svol in conn.execute(
                            f"SELECT type_id, sell_volume FROM market_prices WHERE region_id = ? AND type_id IN ({ph})",
                            (region_id, *chunk),
                        ).fetchall():
                            liq_map.setdefault(int(tid_r), {})["sell_volume"] = float(svol or 0.0)
            if "price_history" in tables:
                ph_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(price_history)").fetchall()}
                if {"type_id", "region_id", "date", "average", "highest", "lowest", "volume"} <= ph_cols:
                    for i in range(0, len(ids), 500):
                        chunk = ids[i : i + 500]
                        ph = ",".join("?" for _ in chunk)
                        for tid_r, avg_p, daily_v, sell_dom in conn.execute(
                            f"SELECT type_id, AVG(average), AVG(volume), "
                            f"AVG(CASE WHEN highest > lowest THEN (average - lowest) * 1.0 / (highest - lowest) ELSE NULL END) "
                            f"FROM price_history "
                            f"WHERE region_id = ? AND date >= date('now', '-10 days') AND type_id IN ({ph}) "
                            f"GROUP BY type_id",
                            (region_id, *chunk),
                        ).fetchall():
                            entry = liq_map.setdefault(int(tid_r), {})
                            entry["avg_price"] = float(avg_p) if avg_p is not None else None
                            entry["daily_volume"] = float(daily_v or 0.0)
                            entry["sell_dominance"] = float(sell_dom) if sell_dom is not None else None
        except Exception:
            liq_map = {}

    # 5. 组装 rows + 汇总
    rows_out: list[dict] = []
    total_cost = 0.0
    total_volume = 0.0
    for tid in sorted(to_buy_map):
        to_buy = to_buy_map[tid]
        pm = prices.get(tid, {})
        meta = tiers.get(tid, {})
        liq = liq_map.get(tid, {})
        buy_p = float(pm.get("buy") or 0.0)
        sell_p = float(pm.get("sell") or 0.0)
        sell_vol = float(liq.get("sell_volume") or 0.0)
        dft_dir = str(meta.get("default_order_type") or "sell")
        order_type, is_override = tiered_pricing.resolve_order_type(tid, dft_dir, overrides, global_mode=price_type)
        auto_promoted_sell = False
        liquidity_reason = ""
        if price_type == "tiered" and not is_override and order_type == "buy":
            promoted, reason = tiered_pricing.evaluate_sell_dominant(
                buy_p,
                sell_p,
                avg_price=liq.get("avg_price"),
                sell_dominance=liq.get("sell_dominance"),
            )
            if promoted:
                order_type = "sell"
                auto_promoted_sell = True
                liquidity_reason = reason
        sell_short = bool((sell_vol > 0 and to_buy > sell_vol) or (sell_vol == 0 and sell_p <= 0))
        if price_type == "tiered":
            raw_p = buy_p if order_type == "buy" else sell_p
            if raw_p <= 0:
                raw_p = sell_p if order_type == "buy" else buy_p
            price = raw_p * mult
        else:
            price = _pick_price(pm, price_type) * mult
        subtotal = to_buy * price
        vol = to_buy * volumes.get(tid, 0.0)
        rows_out.append(
            {
                "type_id": tid,
                "name": names.get(tid, str(tid)),
                "zh_name": (zh_en.get(tid) or (None, None))[0],
                "en_name": (zh_en.get(tid) or (None, None))[1],
                "need": need_map[tid],
                "owned": owned_map[tid],
                "to_buy": to_buy,
                "price": price,
                "buy_price": buy_p,
                "sell_price": sell_p,
                "order_type": order_type,
                "default_order_type": dft_dir,
                "is_override": is_override,
                "auto_promoted_sell": auto_promoted_sell,
                "liquidity_reason": liquidity_reason,
                "sell_volume": sell_vol,
                "sell_short": sell_short,
                "tier_label": str(meta.get("tier_label") or t("非标/组件", "Non-standard/components")),
                "total": subtotal,
                "volume": vol,
                "spread": _spread(pm, to_buy),
            }
        )
        total_cost += subtotal
        total_volume += vol
    return rows_out, total_cost, total_volume


def _item_meta_entry(conn, mid: int) -> dict:
    """材料条目的元数据骨架 `{name, total_qty, volume}`（`expand_material_requirements` 同结构）。

    制造与科研两条取料分支都要它：抄第二遍就会出现「科研材料那一格没名字 / 体积算 0」。
    """
    v = conn.execute("SELECT volume FROM item WHERE type_id=?", (mid,)).fetchone()
    return {
        "name": _resolve_name(conn, mid),
        "total_qty": 0.0,
        "volume": float(v[0]) if v and v[0] else 0.0,
    }


def collect_direct_materials(conn, plans: list[dict]) -> dict[int, dict]:
    """聚合各计划的直接材料（recipe 一层，非递归），排除由子项产线自制的组件。

    母项拆解后：有子线的组件改为买其原材料（子线计划已计入），未拆解的组件直接采购；
    子线被删后组件回到待采购。返回格式对齐 expand_material_requirements：
    {type_id: {"name", "total_qty", "volume"}}

    **科研行（拷贝/发明/研究）也要列**：量由 `plan_execution.material_requirements` 给出
    （已按作业次数算好：发明 = 总尝试次数 ×（数据核心 + 解码器）），与启动闸门
    `check_materials`、待采购聚合 `aggregate_procurement` 同一条路径。
    以前这里整行 `continue`，于是「填料总表」只列制造材料 —— 计划表报缺数据核心/解码器、
    这张表却一种都不列（用户 2026-10-06 报，与待采购那个是同一个根因面）。
    """
    sub_prod_ids = {
        p.get("product_type_id")
        for p in plans
        if p.get("product_type_id") and int(p.get("child_level") or p.get("sub_level") or 0) > 0
    }
    result: dict[int, dict] = {}
    for plan in plans:
        if is_science(plan.get("activity")):
            if _plan_total_runs(plan) <= 0:
                continue  # 与 aggregate_procurement 同一口径：0 轮不贡献需求
            for req in _science_material_requirements(plan):
                mid = int(req["type_id"])
                need = float(req.get("need") or 0)
                if need <= 0:
                    continue
                entry = result.get(mid)
                if entry is None:
                    entry = result[mid] = _item_meta_entry(conn, mid)
                entry["total_qty"] += need
            continue
        pid = plan.get("product_type_id")
        if not pid:
            continue
        total_runs = _plan_total_runs(plan)
        if total_runs <= 0:
            continue  # 与 aggregate_procurement 同一口径：0 轮不贡献需求
        me = int(plan.get("me_level") or 0)
        runs = max(int(plan.get("runs") or 0), 0)
        parallels = max(int(plan.get("parallels") or 1), 1)
        act, mats = _direct_recipe_materials(conn, pid, plan.get("activity"))
        if not mats:
            continue
        eff_me = 0 if act == ACTIVITY_REACTION else me
        for mid, qty, wf in mats:
            if mid in sub_prod_ids:
                continue  # 自制组件：由子项产线覆盖，买其原材料（子线计划已计入）
            # 逐线（逐作业）取整再求和：与 aggregate_procurement / 启动闸门同口径
            need = _manufacturing_need(qty, wf, eff_me, runs, parallels)
            entry = result.get(mid)
            if entry is None:
                entry = result[mid] = _item_meta_entry(conn, mid)
            entry["total_qty"] += need
    return result
