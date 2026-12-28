"""生产计划共享落库 — 统一「加入制造规划」的检查/落库/重算。

把 industry_view._on_plan_add 的完整流程抽为共享函数，供仓库右键、查询页复用。
评分（ScoreWorker）与 AddPlanDialog 是 UI 层组件，编排由调用方（plan_service_add_flow）完成。
"""

from __future__ import annotations

from typing import Any

from core.constants import (
    PLAN_ACTIVE_STATUSES,
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    PLAN_TERMINAL_STATUSES,
    PLAN_UNFINISHED_STATUSES,
)
from core.container import get_container
from core.logger import log
from core.sql_utils import chunked, in_placeholders
from services.esi.char_config_resolver import resolve_char_config
from services.infra import name_resolver


def _placeholders(values: tuple[str, ...]) -> str:
    """状态集合 → 参数化 `IN (...)` 占位串（值必须继续作为参数传入）。"""
    return ",".join("?" for _ in values)


def calculate_plan_metrics(
    plan_input: dict,
    *,
    char_name: str = "",
    mat_price_type: str = "buy",
    prod_price_type: str = "sell",
    mat_mult: float = 1.0,
    prod_mult: float = 1.0,
) -> dict:
    """用统一方法计算派生指标（profit/margin/score/iskph/material_cost/calculated_time/daily_output）。"""
    actual_char_name = (plan_input.get("char_name") or "").strip() or char_name
    actual_config = resolve_char_config(char_name=actual_char_name)
    return dict(
        get_container()
        .scoring_service()
        .calculate_plan_metrics(
            plan_input,
            actual_config,
            price_type_mat=mat_price_type,
            price_type_prod=prod_price_type,
            mat_mult=mat_mult,
            prod_mult=prod_mult,
        )
    )


def insert_plan(
    type_id: int,
    product_name: str,
    data: dict,
    *,
    mat_hub: str = "Jita",
    sell_hub: str = "Jita",
    facility: str = "",
    solar_system_id: int | None = None,
    mat_hangar_id: int | None = None,
    deposit_hangar_id: int | None = None,
    metrics: dict | None = None,
) -> int:
    """INSERT 一条 pending 制造计划（24 列，含派生指标），返回 plan_id。"""
    metrics = metrics or {}
    with get_container().db.connect("user") as conn:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(production_plans)").fetchall()}
        has_mkt_cols = "market_margin" in cols and "personal_margin" in cols
        if has_mkt_cols:
            cur = conn.execute(
                "INSERT INTO production_plans "
                "(product_type_id, product_name, runs, parallels, me_level, te_level, "
                "mat_hub, sell_hub, facility, char_name, status, "
                "profit, margin, market_margin, personal_margin, score, iskph, material_cost, "
                "calculated_time, daily_output, created_at, deposit_hangar_id, mat_hangar_id, solar_system_id, "
                "materials_ready) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,'pending',?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                (
                    type_id,
                    product_name,
                    data.get("runs", 1),
                    data.get("parallels", 1),
                    data.get("me", 0),
                    data.get("te", 0),
                    mat_hub,
                    sell_hub,
                    facility,
                    data.get("char", ""),
                    metrics.get("profit", 0),
                    metrics.get("margin", 0),
                    metrics.get("market_margin", metrics.get("margin", 0)),
                    metrics.get("personal_margin", metrics.get("margin", 0)),
                    metrics.get("score", 0),
                    metrics.get("iskph", 0),
                    metrics.get("material_cost", 0),
                    metrics.get("calculated_time", 0),
                    metrics.get("daily_output", 0),
                    datetime_now_str(),
                    deposit_hangar_id,
                    mat_hangar_id,
                    solar_system_id,
                ),
            )
        else:
            cur = conn.execute(
                "INSERT INTO production_plans "
                "(product_type_id, product_name, runs, parallels, me_level, te_level, "
                "mat_hub, sell_hub, facility, char_name, status, "
                "profit, margin, score, iskph, material_cost, "
                "calculated_time, daily_output, created_at, deposit_hangar_id, mat_hangar_id, solar_system_id, "
                "materials_ready) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,'pending',?,?,?,?,?,?,?,?,?,?,?,1)",
                (
                    type_id,
                    product_name,
                    data.get("runs", 1),
                    data.get("parallels", 1),
                    data.get("me", 0),
                    data.get("te", 0),
                    mat_hub,
                    sell_hub,
                    facility,
                    data.get("char", ""),
                    metrics.get("profit", 0),
                    metrics.get("margin", 0),
                    metrics.get("score", 0),
                    metrics.get("iskph", 0),
                    metrics.get("material_cost", 0),
                    metrics.get("calculated_time", 0),
                    metrics.get("daily_output", 0),
                    datetime_now_str(),
                    deposit_hangar_id,
                    mat_hangar_id,
                    solar_system_id,
                ),
            )
        rowid = cur.lastrowid
        plan_id = int(rowid) if rowid is not None else -1
    if plan_id > 0:
        from services.industry.plan_execution import ensure_plan_auto_bind

        try:
            ensure_plan_auto_bind(plan_id)
        except Exception:
            log.exception("新增计划 %s 自动绑定失败", plan_id)
    return plan_id


def insert_plans_batch(rows: list[dict], *, auto_bind: bool = True) -> list[int]:
    """批量 INSERT 多条 pending 制造计划（一次连接/事务），返回 plan_id 列表。

    rows: 与 insert_plan 参数同构的 dict，含 type_id/product_name/data/metrics 及可选字段。
    auto_bind: True 时每条新计划无绑定且库存有可用蓝图则自动绑定（供「加入制造规划」）。
               调用方随后用 bind_blueprints_many 显式绑定时应传 False，避免抢图冲突。
    """
    if not rows:
        return []
    ids: list[int] = []
    with get_container().db.connect("user") as conn:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(production_plans)").fetchall()}
        has_mkt_cols = "market_margin" in cols and "personal_margin" in cols
        for r in rows:
            metrics = r.get("metrics") or {}
            data = r.get("data", {})
            if has_mkt_cols:
                cur = conn.execute(
                    "INSERT INTO production_plans "
                    "(product_type_id, product_name, runs, parallels, me_level, te_level, "
                    "mat_hub, sell_hub, facility, char_name, status, "
                    "profit, margin, market_margin, personal_margin, score, iskph, material_cost, "
                    "calculated_time, daily_output, created_at, deposit_hangar_id, mat_hangar_id, solar_system_id, "
                    "materials_ready) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,'pending',?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                    (
                        r["type_id"],
                        r.get("product_name", ""),
                        data.get("runs", 1),
                        data.get("parallels", 1),
                        data.get("me", 0),
                        data.get("te", 0),
                        r.get("mat_hub", "Jita"),
                        r.get("sell_hub", "Jita"),
                        r.get("facility", ""),
                        data.get("char", ""),
                        metrics.get("profit", 0),
                        metrics.get("margin", 0),
                        metrics.get("market_margin", metrics.get("margin", 0)),
                        metrics.get("personal_margin", metrics.get("margin", 0)),
                        metrics.get("score", 0),
                        metrics.get("iskph", 0),
                        metrics.get("material_cost", 0),
                        metrics.get("calculated_time", 0),
                        metrics.get("daily_output", 0),
                        datetime_now_str(),
                        r.get("deposit_hangar_id"),
                        r.get("mat_hangar_id"),
                        r.get("solar_system_id"),
                    ),
                )
            else:
                cur = conn.execute(
                    "INSERT INTO production_plans "
                    "(product_type_id, product_name, runs, parallels, me_level, te_level, "
                    "mat_hub, sell_hub, facility, char_name, status, "
                    "profit, margin, score, iskph, material_cost, "
                    "calculated_time, daily_output, created_at, deposit_hangar_id, mat_hangar_id, solar_system_id, "
                    "materials_ready) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,'pending',?,?,?,?,?,?,?,?,?,?,?,1)",
                    (
                        r["type_id"],
                        r.get("product_name", ""),
                        data.get("runs", 1),
                        data.get("parallels", 1),
                        data.get("me", 0),
                        data.get("te", 0),
                        r.get("mat_hub", "Jita"),
                        r.get("sell_hub", "Jita"),
                        r.get("facility", ""),
                        data.get("char", ""),
                        metrics.get("profit", 0),
                        metrics.get("margin", 0),
                        metrics.get("score", 0),
                        metrics.get("iskph", 0),
                        metrics.get("material_cost", 0),
                        metrics.get("calculated_time", 0),
                        metrics.get("daily_output", 0),
                        datetime_now_str(),
                        r.get("deposit_hangar_id"),
                        r.get("mat_hangar_id"),
                        r.get("solar_system_id"),
                    ),
                )
            rowid = cur.lastrowid
            ids.append(int(rowid) if rowid is not None else -1)
    if auto_bind:
        from services.industry.plan_execution import ensure_plan_auto_bind

        for pid in ids:
            if pid <= 0:
                continue
            try:
                ensure_plan_auto_bind(pid)
            except Exception:
                log.warning("批量新增计划 %s 自动绑定失败", pid, exc_info=True)
    return ids


def datetime_now_str() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def enrich_plan_hangar_names(rows: list[dict], hangar_names: dict[int, str]) -> list[dict]:
    """为计划行补派生显示字段（内存，不落库）。

    - ``facility`` 为空且有材料机库 → 显示材料机库名称；
    - ``output_hangar`` = 输出机库（deposit_hangar_id）名称，无则空串。
    """
    for row in rows:
        hid = row.get("mat_hangar_id")
        if not row.get("facility") and hid in hangar_names:
            row["facility"] = hangar_names[hid]
        deposit = row.get("deposit_hangar_id")
        row["output_hangar"] = hangar_names.get(deposit, "") if deposit else ""
    return rows


def _load_enrich_data(conn):
    """一次连接内收集 owned_bp / prod_to_bp / hangar_names / 蓝图绑定张数（供 _enrich_rows 复用）。"""
    owned_bp = {r[0] for r in conn.execute("SELECT DISTINCT blueprint_type_id FROM user_blueprints").fetchall()}
    prod_to_bp: dict[int, list[int]] = {}
    #: 蓝图 → 它造出来的物品（图标用）—— 同一个查询顺手建反向表
    bp_to_prod: dict[int, int] = {}
    for tid, bpid in conn.execute(
        "SELECT product_type_id, blueprint_type_id FROM bp.blueprint_products WHERE activity='manufacturing'"
    ).fetchall():
        prod_to_bp.setdefault(tid, []).append(bpid)
        bp_to_prod.setdefault(int(bpid), int(tid))
    hangar_names = dict(conn.execute("SELECT id, name FROM hangars").fetchall())
    # 蓝图绑定张数（关联表口径）：plan_id -> [blueprint_id,...]；并行产线条数 need 张
    binding_map: dict[int, list[int]] = {}
    try:
        for pid, bpid in conn.execute(
            "SELECT b.plan_id, b.blueprint_id FROM plan_blueprint_bindings b "
            "JOIN production_plans pp ON pp.id=b.plan_id ORDER BY b.blueprint_id"
        ).fetchall():
            binding_map.setdefault(int(pid), []).append(int(bpid))
    except Exception:
        log.debug("旧库无 plan_blueprint_bindings 表，绑定张数回退单值列", exc_info=True)
    need_map: dict[int, int] = {}
    for pid, par in conn.execute("SELECT id, COALESCE(parallels,1) FROM production_plans").fetchall():
        need_map[int(pid)] = max(int(par), 1)
    # 各蓝图能覆盖几条并行产线 = 该行**份数**（一张蓝图只能进一个作业）—— 与
    # plan_execution.blueprint_line_capacity 同一规则，界面「蓝图」列的 ✔/差N 按它比。
    from services.industry.plan_execution import blueprint_line_capacity

    cap_map: dict[int, int] = {
        int(bid): blueprint_line_capacity(quantity)
        for bid, quantity in conn.execute("SELECT id, quantity FROM user_blueprints").fetchall()
    }
    # 各蓝图的 ME/TE —— 逐线计算的等级来源（逐线只按绑定蓝图的等级算）
    bp_level: dict[int, tuple[int, int]] = {
        int(bid): (int(me or 0), int(te or 0))
        for bid, me, te in conn.execute("SELECT id, me_level, te_level FROM user_blueprints").fetchall()
    }
    return {
        "owned_bp": owned_bp,
        "prod_to_bp": prod_to_bp,
        "bp_to_prod": bp_to_prod,
        "hangar_names": hangar_names,
        "binding_map": binding_map,
        "need_map": need_map,
        "bp_level": bp_level,
        "cap_map": cap_map,
    }


def _line_levels(bound: list[int], need: int, bp_level: dict[int, tuple[int, int]]) -> list[tuple[int, int]]:
    """逐线 ME/TE 列表（长度 = need 条产线）。

    - 第 i 条线 = 第 i 个绑定蓝图的 (me, te)（绑定顺序由 `binding_map` 的
      `ORDER BY blueprint_id` 保证稳定）
    - **未绑的线**取「已绑里最差那张」：ME 只影响材料、TE 只影响时长，
      故 `min(me)` 与 `min(te)` **分别取**（各自取最差即各自的保守界）
    - **一张都没绑** → 返回 ``[]``，由 `calculate_plan_metrics` 回退计划级 me/te
    """
    levels = [bp_level[b] for b in bound if b in bp_level]
    if not levels:
        return []
    worst_me = min(me for me, _te in levels)
    worst_te = min(te for _me, te in levels)
    out = list(levels[:need])
    out.extend([(worst_me, worst_te)] * max(0, need - len(out)))
    return out


def _enrich_rows(rows: list[dict], enrich: dict) -> list[dict]:
    """补 has_image/group_id/child_level/category/icon_type_id + 机库显示名 + 蓝图绑定张数（不落库）。"""
    owned_bp = enrich["owned_bp"]
    prod_to_bp = enrich["prod_to_bp"]
    bp_to_prod = enrich.get("bp_to_prod") or {}
    hangar_names = enrich["hangar_names"]
    binding_map = enrich["binding_map"]
    need_map = enrich["need_map"]
    bp_level = enrich["bp_level"]
    cap_map = enrich["cap_map"]
    from services.industry.plan_job_kinds import product_is_blueprint

    for row in rows:
        ptid = row.get("product_type_id")
        has_bp = bool(row.get("assigned_blueprint_id")) or any(
            b in owned_bp for b in prod_to_bp.get(int(ptid or 0), [])
        )
        row["has_image"] = has_bp
        row["group_id"] = row.get("group_number", 0)
        row["child_level"] = row.get("sub_level", 0)
        # 图标用的 type_id：科研行的产物是**蓝图**，而图标缓存里只有物品（没有蓝图 png）——
        # 直接拿 product_type_id 去查必然查不到，界面就退回类别首字（「科」）。
        # 取「这张蓝图造出来的那个物品」的图标；反查不到留 0，界面自己回退。
        row["icon_type_id"] = (
            bp_to_prod.get(int(ptid or 0), 0) if product_is_blueprint(row.get("activity")) else int(ptid or 0)
        )
        # 绑定张数：关联表优先，回退单值列
        pid = row.get("id")
        if pid is not None:
            bound = binding_map.get(int(pid))
            if bound is None and row.get("assigned_blueprint_id"):
                bound = [row["assigned_blueprint_id"]]
            row["bound_blueprint_ids"] = list(bound) if bound else []
            row["need_blueprints"] = int(need_map.get(int(pid), 1))
            # 覆盖条数按容量比（BPO 一条顶全部、BPC 行按份数），界面据此显示 ✔N/M 或 差N张
            need_n = row["need_blueprints"]
            row["bound_capacity"] = sum(min(int(cap_map.get(b, 0)), need_n) for b in row["bound_blueprint_ids"])
            row["line_levels"] = _line_levels(row["bound_blueprint_ids"], row["need_blueprints"], bp_level)
        else:
            row["bound_blueprint_ids"] = []
            row["need_blueprints"] = 1
            row["bound_capacity"] = 0
            row["line_levels"] = []

    # 类别：优先按行存的 activity（同一张蓝图可能既有制造计划又有拷贝计划，
    # 蓝图反查无法区分）；activity 缺失/未知的历史行才回退蓝图反查。
    from services.industry.plan_category import category_for_activity, load_category_map

    rows_needing_lookup = [r for r in rows if not str(r.get("activity") or "").strip() and r.get("blueprint_type_id")]
    cat_map: dict[int, str] = {}
    if rows_needing_lookup:
        bp_ids = [int(r["blueprint_type_id"]) for r in rows_needing_lookup]
        with get_container().db.connect("bp") as bp_conn:
            cat_map = load_category_map(bp_conn, bp_ids)
    for row in rows:
        act = str(row.get("activity") or "").strip()
        if act:
            row["category"] = category_for_activity(act)
        else:
            row["category"] = cat_map.get(int(row.get("blueprint_type_id") or 0), "manufacturing")
        # 解码器名（计划表「解码器」列排序/展示用；无 → 空）
        if row.get("decryptor_type_id"):
            from domain.research import get_decryptor

            d = get_decryptor(row.get("decryptor_type_id"))
            row["decryptor_name"] = d.name if d else ""

    enrich_plan_hangar_names(rows, hangar_names)
    return rows


def _fetch_rows(where_sql: str = "", params: tuple = ()) -> list[dict]:
    """SELECT * FROM production_plans（可选 WHERE），统一排序与 enrich。

    ⚠️ **不含**「自制成本/件」（`make_cost`）：那条链路要问评分服务，而本函数也被
    产线小助手的 **5s 轮询**（`load_plans_for_wizard`）调用 —— 成本只挂计划大表的
    `load_plans` 上（理由见 `_attach_make_costs`）。
    """
    with get_container().db.connect("user", "bp", "ref") as conn:
        sql = "SELECT * FROM production_plans"
        if where_sql:
            sql += " WHERE " + where_sql
        # `id ASC` 作稳定 tiebreak：同批插入的计划共享 created_at（如 insert_plans_batch），
        # 只按时间排会得到未定义顺序，拆分出来的两行可能上下乱跳
        sql += " ORDER BY created_at DESC, id ASC"
        c = conn.cursor()
        c.execute(sql, params)
        cols = [d[0] for d in c.description]
        rows = [dict(zip(cols, r, strict=False)) for r in c.fetchall()]
        enrich = _load_enrich_data(conn)
        enriched = _enrich_rows(rows, enrich)
        name_resolver.localize_stored_item_names(conn, enriched, id_key="product_type_id", name_key="product_name")
    return enriched


def _make_cost_hub(row: dict, ps: dict) -> str:
    """本行「自制成本」用的材料 Hub（行自己的 > 全局设置 > Jita）。"""
    return str(row.get("mat_hub") or ps.get("mat_hub") or "Jita")


def _make_cost_hangar(row: dict) -> int:
    """本行「自制成本」用的材料机库 id（0 = 未指定 → helper 按 NPC 设施算）。"""
    return int(row.get("mat_hangar_id") or 0)


def _plan_sub_level(p: dict) -> int:
    """计划行的拆解层级（`sub_level`，旧字段名 `child_level`）。"""
    return int(p.get("child_level") or p.get("sub_level") or 0)


def _plan_group(p: dict) -> int:
    """计划行的拆解组号（`group_number`，enrich 后另有 `group_id` 别名）。"""
    return int(p.get("group_id") or p.get("group_number") or 0)


def _attach_group_make_costs(rows: list[dict], service, *, price_type: str, mat_mult: float, ps: dict) -> None:
    """第二遍：拆解组的**母项**按「同组更深子项的自制单件成本」折算自己的 `make_cost`。

    口径（用户 2026-10-04 拍板）：母项的自制成本 = 料钱 + 作业费 + 研究费，其中
    **同组自制件按它自己的自制单件成本计**（不按买入市价）；其余材料仍按市价。
    折算走 `ScoringService.manufacturing_unit_costs(cost_overrides=...)`，
    所以母项与子项同一套价格口径/机库设施。

    两处关键实现约束：

    1. **子项行必须直接从 user.db 查**（按 `group_number`）—— 不能用当前 filter 的
       `rows`：大表筛成「待排」之类时子项常常不在结果集里，漏掉就会按市价算，
       母项成本虚高（这正是本方法要修的缺陷）。
       **子项行已被删除时**（母项下线自动清理 / 手动删行）从母项
       `subitem_cost_snapshot` 回退删除前固化的自制价（审计 03-11），仍不按市价算。
    2. 按 `sub_level` **降序**处理（深的先算）：嵌套拆解里子项要先按孙项的自制价折算完，
       母项才能读到折算后的子项成本。

    只写回 `rows` 里那些行（被筛掉的组内行只在内存里参与折算）。任何异常都只影响这一列。
    """
    gids = {_plan_group(r) for r in rows}
    gids.discard(0)
    if not gids or service is None:
        return

    sorted_gids = sorted(gids)
    try:
        with get_container().db.connect("user") as conn:
            cur = conn.cursor()
            group_rows: list[dict[str, Any]] = []
            for batch in chunked(sorted_gids):
                placeholders = in_placeholders(len(batch))
                cur.execute(
                    f"SELECT * FROM production_plans WHERE group_number IN ({placeholders})",
                    tuple(batch),
                )
                cols = [d[0] for d in cur.description]
                group_rows.extend(dict(zip(cols, r, strict=False)) for r in cur.fetchall())
    except Exception:
        # 组内行取不到只是少一列精度（母项回退市价），不能让整张计划表加载失败
        log.exception("读拆解组计划行失败，「自制成本/件」按市价口径")
        return

    seen = {int(r.get("id") or 0) for r in rows}
    all_rows = list(rows) + [r for r in group_rows if int(r.get("id") or 0) not in seen]

    # 组内每个计划的自制单件成本（第一遍只算过当前 filter 的行；被筛掉的行在这里补算）
    plan_cost: dict[int, float] = {}
    for r in all_rows:
        if "make_cost" in r and r.get("make_cost") is not None:
            plan_cost[int(r.get("id") or 0)] = float(r["make_cost"])

    missing = [r for r in all_rows if "make_cost" not in r and int(r.get("product_type_id") or 0)]
    buckets: dict[tuple[str, int], list[dict]] = {}
    for r in missing:
        buckets.setdefault((_make_cost_hub(r, ps), _make_cost_hangar(r)), []).append(r)
    for (hub, hangar), bucket in buckets.items():
        try:
            costs = service.manufacturing_unit_costs(
                [int(r["product_type_id"]) for r in bucket],
                mat_hub=hub,
                price_type_mat=price_type,
                mat_mult=mat_mult,
                hangar_id=hangar or None,
            )
        except Exception:
            log.exception("批量算「自制成本/件」失败（拆解组内被筛掉的行）")
            continue
        for r in bucket:
            tid = int(r.get("product_type_id") or 0)
            if tid in costs:
                plan_cost[int(r.get("id") or 0)] = float(costs[tid])

    for row in sorted(all_rows, key=lambda r: -_plan_sub_level(r)):
        gid = _plan_group(row)
        tid = int(row.get("product_type_id") or 0)
        lvl = _plan_sub_level(row)
        if not gid or not tid:
            continue
        overrides: dict[int, float] = {}
        for sub in all_rows:
            if _plan_group(sub) != gid or _plan_sub_level(sub) <= lvl:
                continue
            sub_tid = int(sub.get("product_type_id") or 0)
            sub_cost = plan_cost.get(int(sub.get("id") or 0))
            if sub_tid and sub_cost:
                overrides[sub_tid] = float(sub_cost)
        # 子项行被删除后（母项下线自动清理 / 手动删行），live 子行取不到自制价 ——
        # 从母项的 `subitem_cost_snapshot` 回退（审计 03-11）；否则母项「自制成本/件」
        # 会静默回退买入市价、偏高。live 值优先，snapshot 只补缺。
        from services.industry.plan_metrics import parse_subitem_snapshot

        for snap_tid, snap_cost in parse_subitem_snapshot(row.get("subitem_cost_snapshot")).items():
            overrides.setdefault(int(snap_tid), snap_cost.unit_cost)
        if not overrides:
            continue
        try:
            new_costs = service.manufacturing_unit_costs(
                [tid],
                mat_hub=_make_cost_hub(row, ps),
                price_type_mat=price_type,
                mat_mult=mat_mult,
                hangar_id=_make_cost_hangar(row) or None,
                cost_overrides=overrides,
            )
        except Exception:
            log.exception("母项自制成本折算失败 plan=%s", row.get("id"))
            continue
        if tid in new_costs:
            plan_cost[int(row.get("id") or 0)] = float(new_costs[tid])

    for row in rows:
        pid = int(row.get("id") or 0)
        if pid in plan_cost:
            row["make_cost"] = plan_cost[pid]


def _attach_make_costs(rows: list[dict]) -> list[dict]:
    """给每行补「自己造一件」的成本 → 派生字段 `make_cost`（算不出 → `None`，界面显示 `—`）。

    完整说明见 docs/dev/module-notes.md 的 services/plan_service.py :: _attach_make_costs 一节。
    """
    if not rows:
        return rows
    from services.infra.user_settings import get_price_settings

    ps = get_price_settings()
    price_type = str(ps.get("mat_price_type") or "sell")
    mat_mult = float(ps.get("mat_mult") or 1.0)

    # ── 第一遍：按 (材料 Hub, 材料机库) 分组批量算所有行 ──
    groups: dict[tuple[str, int], list[int]] = {}
    for row in rows:
        tid = int(row.get("product_type_id") or 0)
        if not tid:
            row["make_cost"] = None
            continue
        groups.setdefault((_make_cost_hub(row, ps), _make_cost_hangar(row)), []).append(tid)

    cost_map: dict[int, float] = {}
    service = None
    if groups:
        try:
            service = get_container().scoring_service()
            for (hub, hangar), type_ids in groups.items():
                cost_map.update(
                    service.manufacturing_unit_costs(
                        type_ids,
                        mat_hub=hub,
                        price_type_mat=price_type,
                        mat_mult=mat_mult,
                        hangar_id=hangar or None,
                    )
                )
        except Exception:
            # 成本补不出来只是少一列信息，绝不能让整张计划表加载失败
            log.exception("批量算「自制成本/件」失败，本列留空")
    for row in rows:
        row["make_cost"] = cost_map.get(int(row.get("product_type_id") or 0))

    # ── 第二遍：拆解母项按同组自制件的自制单件成本折算 ──
    try:
        _attach_group_make_costs(rows, service, price_type=price_type, mat_mult=mat_mult, ps=ps)
    except Exception:
        log.exception("拆解母项「自制成本/件」折算失败，母项沿用市价口径")
    return rows


def load_plan(plan_id: int) -> dict | None:
    """按 id 取单条计划（与 `load_plans` 同一条 `_fetch_rows` + enrich 管线）。

    部分启动必须用它重新取数：调用方改完 `parallels` 与蓝图绑定后，只有重走
    enrich 才能让 `line_levels`/`materials_all_lines` 反映新的产线条数。
    取的是全量 enrich（含绑定表与蓝图等级），`WHERE id=?` 只多一层过滤。
    """
    rows = _fetch_rows("id = ?", (plan_id,))
    return rows[0] if rows else None


def load_plans(filter_key: str) -> list[dict]:
    """加载生产计划列表，并补全蓝图可用标记/类别/机库名称 + 「自制成本/件」。"""
    where = ""
    params: tuple = ()
    if filter_key == "待排":
        where = "status = ?"
        params = (PLAN_STATUS_PENDING,)
    elif filter_key == "运行中":
        where = f"status IN ({_placeholders(PLAN_RUNNING_STATUSES)})"
        params = PLAN_RUNNING_STATUSES
    elif filter_key == "待下线":
        where = "status = 'ready'"
    elif filter_key == "已完成":
        where = f"status IN ({_placeholders(PLAN_TERMINAL_STATUSES)})"
        params = PLAN_TERMINAL_STATUSES
    return _attach_make_costs(_fetch_rows(where, params))


def load_plans_for_wizard() -> list[dict]:
    """产线启动小助手数据源：全部非完成计划（completed/done 排除），走同一 enrich。

    占用区与中部列表共用这一次查询，内存拆用（active 子集 → 占用；选中角色 → 列表）。
    """
    return _fetch_rows(
        f"status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})",
        PLAN_TERMINAL_STATUSES,
    )


def _sub_level(p: dict) -> int:
    return int(p.get("child_level") or p.get("sub_level") or 0)


def _is_shared_child(p: dict) -> bool:
    """跨 ≥2 个母项引用的子行归入「共享组件」区（引用式需求合并）。"""
    raw = (p.get("source_mother_ids") or "").strip()
    if not raw:
        return False
    return sum(1 for x in raw.split(",") if x.strip().isdigit()) >= 2


def group_and_sort_plans(plans: list[dict]) -> list[dict]:
    """母项在前树状排序 + 独立计划 + 独立「共享组件」区殿后。

    有组（group_id!=0）的计划按组聚成连续块，块内母项(child_level==0)居首、
    子项按 sub_level 升序依次在下；跨多母项引用的共享子行提升到独立的
    合成「共享组件」根节点（group_id=-1）下；独立计划（无组）按原顺序殿后。纯函数（无 DB）。
    """
    from services.industry.plan_start_check import pending_children_count
    from services.infra.ui_text import text as t

    grouped: dict[int, list[dict]] = {}
    standalone: list[dict] = []
    shared_children: list[dict] = []
    for p in plans:
        gid = int(p.get("group_id") or p.get("group_number") or 0)
        if _is_shared_child(p):
            shared_children.append(p)
        elif gid:
            grouped.setdefault(gid, []).append(p)
        else:
            standalone.append(p)

    def _group_key(p: dict) -> tuple:
        level = _sub_level(p)
        return (0 if level == 0 else 1, level, int(p.get("id") or 0))

    ordered: list[dict] = []
    for gid in sorted(grouped):
        members = sorted(grouped[gid], key=_group_key)
        for p in members:
            if _sub_level(p) == 0:
                p["_pending_children"] = pending_children_count(p, plans)
        ordered.extend(members)

    if shared_children:
        ordered.append(
            {
                "group_id": -1,
                "group_number": -1,
                "child_level": 0,
                "sub_level": 0,
                "_synthetic": True,
                "product_name": t("共享组件", "Shared components"),
                "id": None,
            }
        )
        ordered.extend(sorted(shared_children, key=lambda p: (0, _sub_level(p), int(p.get("id") or 0))))
    ordered.extend(standalone)
    return ordered


def collect_refresh_type_ids() -> tuple[set[int], int]:
    """收集工业页定向刷新所需的 type_id 集合，并返回其中 5 分钟内已缓存的条数。"""
    with get_container().db.connect("user") as conn:
        rows = conn.execute(
            f"SELECT id, product_type_id FROM production_plans WHERE status IN ({_placeholders(PLAN_ACTIVE_STATUSES)})",
            PLAN_ACTIVE_STATUSES,
        ).fetchall()
        product_ids = {r[1] for r in rows}

    material_ids: set[int] = set()
    if product_ids:
        with get_container().db.connect("bp") as conn:
            for batch in chunked(list(product_ids)):
                placeholders = in_placeholders(len(batch))
                material_rows = conn.execute(
                    "SELECT DISTINCT bm.material_type_id "
                    "FROM blueprint_products bp "
                    "JOIN blueprint_materials bm ON bm.blueprint_type_id=bp.blueprint_type_id "
                    "AND bm.activity=bp.activity "
                    f"WHERE bp.product_type_id IN ({placeholders}) AND bp.activity IN ('manufacturing','reaction')",
                    batch,
                ).fetchall()
                material_ids.update(r[0] for r in material_rows)

    all_ids = product_ids | material_ids
    is_cached = 0
    if all_ids:
        with get_container().db.connect("mkt") as conn:
            for batch in chunked(list(all_ids)):
                ph = in_placeholders(len(batch))
                row = conn.execute(
                    f"SELECT COUNT(*) FROM market_prices WHERE type_id IN ({ph}) "
                    "AND region_id=10000002 "
                    "AND fetch_time > datetime('now', '-5 minutes', 'utc')",
                    batch,
                ).fetchone()
                is_cached += int(row[0]) if row else 0
    return all_ids, is_cached


def save_price_snapshots() -> int:
    """为活跃计划及其物料保存当前 Jita 价格快照，返回保存条数。"""
    with get_container().db.connect("user", "ref", "mkt", "bp") as conn:
        c = conn.cursor()
        c.execute(
            f"SELECT product_type_id FROM production_plans WHERE status IN ({_placeholders(PLAN_UNFINISHED_STATUSES)})",
            PLAN_UNFINISHED_STATUSES,
        )
        plan_pids = list(dict.fromkeys(r[0] for r in c.fetchall()))
        if not plan_pids:
            return 0
        type_ids: set[int] = set()
        for batch in chunked(plan_pids):
            placeholders = in_placeholders(len(batch))
            c.execute(
                "SELECT DISTINCT bm.material_type_id "
                "FROM bp.blueprint_products bp "
                "JOIN bp.blueprint_materials bm "
                "ON bm.blueprint_type_id=bp.blueprint_type_id "
                "AND bm.activity=bp.activity "
                f"WHERE bp.product_type_id IN ({placeholders}) "
                "AND bp.activity IN ('manufacturing','reaction')",
                batch,
            )
            type_ids.update(r[0] for r in c.fetchall())
        type_ids.update(plan_pids)
        count = 0
        for tid in type_ids:
            row = c.execute(
                "SELECT sell_price, buy_price FROM mkt.market_prices WHERE type_id=? AND region_id=10000002 LIMIT 1",
                (tid,),
            ).fetchone()
            if row:
                conn.execute(
                    "INSERT OR IGNORE INTO price_snapshots(type_id,region_id,sell_price,buy_price) "
                    "VALUES (?,10000002,?,?)",
                    (tid, row[0] or 0, row[1] or 0),
                )
                count += 1
        return count


def load_active_plans_for_procurement() -> list[dict]:
    """加载采购对话框所需的活跃计划列表。

    `activity` / `blueprint_type_id` / `decryptor_type_id` 是**科研行取料**用的：
    `plan_aggregator.aggregate_procurement` 对科研行走
    `plan_execution.material_requirements`（数据核心 + 解码器按作业次数算），
    少了这几列会被当成制造行、一份材料都算不出来。
    """
    plans: list[dict] = []
    with get_container().db.connect("user", "ref", "mkt") as conn:
        c = conn.cursor()
        c.execute(
            "SELECT id, product_type_id, product_name, runs, parallels, me_level, mat_hub, sell_hub, "
            "materials_ready, status, deposit_hangar_id, deposited, material_cost, "
            "assigned_blueprint_id, mat_hangar_id, material_short, group_number, sub_level, "
            "activity, blueprint_type_id, decryptor_type_id "
            f"FROM production_plans WHERE status IN ({_placeholders(PLAN_ACTIVE_STATUSES)})",
            PLAN_ACTIVE_STATUSES,
        )
        for pr in c.fetchall():
            plans.append(
                {
                    "id": pr[0],
                    "product_type_id": pr[1],
                    "product_name": pr[2],
                    "runs": pr[3],
                    "parallels": pr[4],
                    "me_level": pr[5],
                    "mat_hub": pr[6],
                    "sell_hub": pr[7],
                    "materials_ready": pr[8],
                    "status": pr[9],
                    "deposit_hangar_id": pr[10],
                    "deposited": pr[11],
                    "material_cost": pr[12],
                    "assigned_blueprint_id": pr[13],
                    "mat_hangar_id": pr[14],
                    "material_short": pr[15],
                    "group_id": pr[16],
                    "child_level": pr[17],
                    "activity": pr[18],
                    "blueprint_type_id": pr[19],
                    "decryptor_type_id": pr[20],
                }
            )
    return plans
