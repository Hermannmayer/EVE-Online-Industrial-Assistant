"""蓝图占用查询、齐套计数、拆解子项估算与并行行构建辅助函数。"""

from __future__ import annotations

from typing import Any

from core.constants import PLAN_RUNNING_STATUSES, PLAN_TERMINAL_STATUSES
from core.container import get_container
from core.logger import log
from services.industry import industry_dialog_queries, plan_execution, plan_rebuild
from services.infra import name_resolver

from .._i18n_text import text as t


def _get_occupied_blueprint_owners(db: Any, *, exclude_plan_id: int | None = None) -> dict[int, dict[str, Any]]:
    """查询被其他活跃计划占用的蓝图 ID 到占用计划信息的映射。"""
    owners: dict[int, dict[str, Any]] = {}
    ph = ",".join("?" for _ in PLAN_TERMINAL_STATUSES)
    params: list[Any] = list(PLAN_TERMINAL_STATUSES)
    extra = ""
    if exclude_plan_id is not None:
        extra = " AND b.plan_id <> ?"
        params.append(int(exclude_plan_id))
    with db.connect("user", "ref") as conn:
        try:
            rows = conn.execute(
                "SELECT b.blueprint_id, pp.id, pp.product_type_id, COALESCE(pp.product_name, ''), "
                "COALESCE(pp.status, 'pending') "
                "FROM plan_blueprint_bindings b "
                "JOIN production_plans pp ON pp.id = b.plan_id "
                f"WHERE pp.status NOT IN ({ph}){extra}",
                tuple(params),
            ).fetchall()
            for bp_id, p_id, p_tid, p_name, p_status in rows:
                owners[int(bp_id)] = {
                    "plan_id": int(p_id),
                    "product_type_id": int(p_tid or 0),
                    "product_name": str(p_name or f"#{p_id}"),
                    "status": str(p_status or "pending").lower(),
                }
            name_resolver.localize_stored_item_names(
                conn, owners.values(), id_key="product_type_id", name_key="product_name"
            )
        except Exception:
            log.debug("查询蓝图占用计划映射失败", exc_info=True)
    return owners


def _count_free_blueprints(
    db: Any, plan: dict[str, Any], *, exclude_plan_id: int | None = None
) -> tuple[int, int, bool]:
    """返回计划对应库存蓝图的 (可用空闲份数, 被其他活跃计划占用份数, 是否存在BPO)。"""
    data = industry_dialog_queries.get_blueprint_picker_data(db, plan)
    bp_tid = data.get("type_id")
    is_bp = bool(data.get("is_blueprint", True))
    if not bp_tid or not is_bp:
        return 0, 0, False
    raw_options = list(data.get("options") or [])
    if not raw_options:
        return 0, 0, False
    pid = exclude_plan_id if exclude_plan_id is not None else int(plan.get("id") or 0)
    occupied = plan_execution.get_occupied_blueprint_ids(db, exclude_plan_id=pid if pid > 0 else None)
    has_bpo = False
    free_cnt = 0
    occ_cnt = 0
    for opt in raw_options:
        oid = int(opt["id"])
        if opt.get("is_bpo"):
            has_bpo = True
            free_cnt += 1
        elif oid in occupied:
            occ_cnt += 1
        else:
            free_cnt += 1
    return free_cnt, occ_cnt, has_bpo


def _estimate_decompose_line_summary(
    mother: dict[str, Any], line: dict[str, Any], ps: dict[str, Any]
) -> tuple[float | None, float | None]:
    """估算单条拆解子项的预期利润与时长。"""
    from services.esi.char_config_resolver import resolve_char_config
    from services.market.scoring_service import ScoringService

    try:
        char_name = str(mother.get("char_name") or "").strip()
        char_config = resolve_char_config(char_name=char_name) if char_name else {}
        metrics = ScoringService.calculate_plan_metrics(
            {
                "product_type_id": line["product_type_id"],
                "me_level": int(line.get("me_level") or 0),
                "te_level": int(line.get("te_level") or 0),
                "runs": int(line.get("runs") or 1),
                "parallels": int(line.get("parallels") or 1),
                "solar_system_id": mother.get("solar_system_id"),
                "mat_hangar_id": mother.get("mat_hangar_id"),
            },
            char_config,
            mat_hub=ps.get("mat_hub"),
            sell_hub=ps.get("prod_hub"),
            price_type_mat=ps.get("mat_price_type"),
            price_type_prod=ps.get("prod_price_type"),
            mat_mult=float(ps.get("mat_mult") or 1.0),
            prod_mult=float(ps.get("prod_mult") or 1.0),
            system_id=mother.get("solar_system_id"),
        )
        profit = metrics.get("profit")
        dur = metrics.get("calculated_time")
        return (
            float(profit) if isinstance(profit, int | float) else None,
            float(dur) if isinstance(dur, int | float) else None,
        )
    except Exception:
        log.debug("拆解子项利润估算失败 product_type_id=%s", line.get("product_type_id"), exc_info=True)
        return None, None


def _build_child_parallel_rows(
    parents: list[dict[str, Any]],
    children: list[dict[str, Any]],
    overrides: dict[int, int] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """构建子项并行排产预览行并返回是否全部满足缺口覆盖。"""
    c = get_container()
    demand_map, output_per_run, durations, available_map = industry_dialog_queries.get_child_parallel_data(
        c.db, parents + children, children
    )
    ov = overrides or {}
    rows: list[dict[str, Any]] = []
    can_accept = True
    with c.db.connect("ref") as ref_conn:
        name_map = name_resolver.resolve_item_display_names_batch(
            ref_conn, [int(child["product_type_id"]) for child in children]
        )
    for child in children:
        cid = int(child["id"])
        tid = int(child["product_type_id"])
        demand = int(demand_map.get(tid, 0))
        available = int(available_map.get(tid, 0))
        per_run = max(int(output_per_run.get(tid, 1)), 1)
        locked = str(child.get("status") or "").lower() in PLAN_RUNNING_STATUSES
        if locked:
            parallels = int(child.get("parallels") or 1)
            runs = int(child.get("runs") or 1)
        else:
            target_p = max(1, min(1000, int(ov.get(cid, child.get("parallels") or 1))))
            parallels, runs, _net_lines = plan_rebuild.plan_net_runs(demand, per_run, available, target_p)
        output = parallels * runs * per_run
        short = bool(demand and output + available < demand)
        if short and not locked:
            can_accept = False
        gap = demand - available - output
        ledger = t(
            f"库存 {available:,}｜净缺口 {max(0, demand - available):,}",
            f"Stock {available:,} | Net gap {max(0, demand - available):,}",
        )
        if short:
            head = (
                t("在产，并行/流程数均只读", "In production; parallelism/runs are read-only")
                if locked
                else t("不足", "Short")
            )
            check_text, check_token = (
                t(f"{head}（还差 {gap:,}）｜{ledger}", f"{head} (short {gap:,}) | {ledger}"),
                "ACCENT_RED",
            )
        elif locked:
            check_text, check_token = (
                t(
                    f"在产，并行/流程数均只读｜{ledger}",
                    f"In production; parallelism/runs are read-only | {ledger}",
                ),
                "ACCENT_GREEN",
            )
        else:
            check_text, check_token = f"✓ {ledger}", "ACCENT_GREEN"
        rows.append(
            {
                "plan_id": cid,
                "product_type_id": tid,
                "name": name_map.get(tid, str(tid)),
                "duration": durations.get(tid, ""),
                "demand": demand,
                "available": available,
                "net_demand": max(0, demand - available),
                "per_run": per_run,
                "parallels": parallels,
                "runs": runs,
                "output": output,
                "locked": locked,
                "short": short,
                "check": check_text,
                "check_token": check_token,
            }
        )
    return rows, can_accept
