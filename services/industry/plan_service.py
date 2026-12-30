"""生产计划共享落库 — 统一「加入制造规划」的检查/落库/重算。

把 industry_view._on_plan_add 的完整流程抽为共享函数，供仓库右键、查询页复用。
行富化、机库名补齐与自制成本估算见 ``plan_service_enrich``。
"""

from __future__ import annotations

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
from services.industry.plan_service_enrich import (
    _attach_group_make_costs,
    _attach_make_costs,
    _enrich_rows,
    _line_levels,
    _load_enrich_data,
    _make_cost_hangar,
    _make_cost_hub,
    _plan_group,
    _plan_sub_level,
    enrich_plan_hangar_names,
)
from services.infra import name_resolver

__all__ = [
    "_attach_group_make_costs",
    "_attach_make_costs",
    "_enrich_rows",
    "_fetch_rows",
    "_is_shared_child",
    "_line_levels",
    "_load_enrich_data",
    "_make_cost_hangar",
    "_make_cost_hub",
    "_placeholders",
    "_plan_group",
    "_plan_sub_level",
    "_sub_level",
    "calculate_plan_metrics",
    "collect_refresh_type_ids",
    "datetime_now_str",
    "enrich_plan_hangar_names",
    "get_container",
    "group_and_sort_plans",
    "insert_plan",
    "insert_plans_batch",
    "load_active_plans_for_procurement",
    "load_plan",
    "load_plans",
    "load_plans_for_wizard",
    "save_price_snapshots",
]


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
    get_container().plan_repo.ensure_table()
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
        from services.industry.plan_bp_binding import ensure_plan_auto_bind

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
        from services.industry.plan_bp_binding import ensure_plan_auto_bind

        for pid in ids:
            if pid <= 0:
                continue
            try:
                ensure_plan_auto_bind(pid)
            except Exception:
                log.warning("批量新增计划 %s 自动绑定失败", pid, exc_info=True)
    return ids


def datetime_now_str() -> str:
    """返回当前 UTC 时间字符串（YYYY-MM-DD HH:MM:SS）。"""
    from datetime import UTC, datetime

    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _fetch_rows(where_sql: str = "", params: tuple = ()) -> list[dict]:
    """SELECT * FROM production_plans（可选 WHERE），统一排序与 enrich。

    不含「自制成本/件」（`make_cost`），以免拖慢产线小助手的 5s 轮询。
    """
    with get_container().db.connect("user", "bp", "ref") as conn:
        sql = "SELECT * FROM production_plans"
        if where_sql:
            sql += " WHERE " + where_sql
        sql += " ORDER BY created_at DESC, id ASC"
        c = conn.cursor()
        c.execute(sql, params)
        cols = [d[0] for d in c.description]
        rows = [dict(zip(cols, r, strict=False)) for r in c.fetchall()]
        enrich = _load_enrich_data(conn)
        enriched = _enrich_rows(rows, enrich)
        name_resolver.localize_stored_item_names(conn, enriched, id_key="product_type_id", name_key="product_name")
    return enriched


def load_plan(plan_id: int) -> dict | None:
    """按 id 取单条计划（与 `load_plans` 同一条 `_fetch_rows` + enrich 管线）。"""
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
    """产线启动小助手数据源：全部非完成计划（completed/done 排除），走同一 enrich。"""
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
    """母项在前树状排序 + 独立计划 + 独立「共享组件」区殿后。"""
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
    """加载采购对话框所需的活跃计划列表（含科研行取料字段）。"""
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
