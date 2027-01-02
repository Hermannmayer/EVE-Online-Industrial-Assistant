"""计划需求展开与蓝图/库存/市场价批量查询，供计划聚合与绑定弹窗共用。"""

from __future__ import annotations

from typing import Any

from core.logger import log
from core.sql_utils import chunked, in_placeholders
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
from services.storage.blueprint_reader import get_blueprint_products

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
_SOURCE_TPL_EN = {
    ACTIVITY_COPYING: "Source for {act}",
    ACTIVITY_INVENTION: "{act} Input",
}
#: ME/TE 研究行：模板里的活动词取术语中心的聚合键 `research`（"研究"），
#: 不是 `researching_material_efficiency` 那个长名（否则成「被材料效率研究蓝图」）。
_RESEARCH_SOURCE_TPL = "被{act}蓝图"  # 被研究蓝图
_RESEARCH_SOURCE_TPL_EN = "Source for {act}"


def _source_label(activity: str | None) -> str:
    """「用途/来源」列文案 —— 这张蓝图在本计划里是干什么用的。

    活动名一律走术语中心或 `is_english()` 语言分支。
    """
    from services.infra.ui_text import is_english

    act = normalize(activity)
    en_mode = is_english()
    tpl = (_SOURCE_TPL_EN if en_mode else _SOURCE_TPL).get(act)
    if tpl:
        return tpl.format(act=term.activity(act))
    if act in (ACTIVITY_RESEARCH_ME, ACTIVITY_RESEARCH_TE):
        return (_RESEARCH_SOURCE_TPL_EN if en_mode else _RESEARCH_SOURCE_TPL).format(act=term.activity("research"))
    return f"{term.activity(act)} Blueprint" if en_mode else f"{term.activity(act)}蓝图"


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
        from services.industry.invention_source import resolve_invention_source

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
    from services.infra.ui_text import text as t

    if activity != ACTIVITY_INVENTION:
        return ""
    return "" if blueprint_type_ids(conn, [bp_tid]) else t("（遗物）", " (Relic)")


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
