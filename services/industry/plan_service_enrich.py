"""生产计划行富化、机库名补齐与自制单件成本估算逻辑。"""

from __future__ import annotations

from typing import Any

from core.logger import log
from core.sql_utils import chunked, in_placeholders


def _get_container():
    """延迟通过 plan_service 读取容器，确保测试 monkeypatch plan_service.get_container 生效。"""
    from services.industry import plan_service as _plan_service

    return _plan_service.get_container()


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
    bp_to_prod: dict[int, int] = {}
    for tid, bpid in conn.execute(
        "SELECT product_type_id, blueprint_type_id FROM bp.blueprint_products WHERE activity='manufacturing'"
    ).fetchall():
        prod_to_bp.setdefault(tid, []).append(bpid)
        bp_to_prod.setdefault(int(bpid), int(tid))
    hangar_names = dict(conn.execute("SELECT id, name FROM hangars").fetchall())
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
    from services.industry.plan_execution import blueprint_line_capacity

    cap_map: dict[int, int] = {
        int(bid): blueprint_line_capacity(quantity)
        for bid, quantity in conn.execute("SELECT id, quantity FROM user_blueprints").fetchall()
    }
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
        row["icon_type_id"] = (
            bp_to_prod.get(int(ptid or 0), 0) if product_is_blueprint(row.get("activity")) else int(ptid or 0)
        )
        pid = row.get("id")
        if pid is not None:
            bound = binding_map.get(int(pid))
            if bound is None and row.get("assigned_blueprint_id"):
                bound = [row["assigned_blueprint_id"]]
            row["bound_blueprint_ids"] = list(bound) if bound else []
            row["need_blueprints"] = int(need_map.get(int(pid), 1))
            need_n = row["need_blueprints"]
            row["bound_capacity"] = sum(min(int(cap_map.get(b, 0)), need_n) for b in row["bound_blueprint_ids"])
            row["line_levels"] = _line_levels(row["bound_blueprint_ids"], row["need_blueprints"], bp_level)
        else:
            row["bound_blueprint_ids"] = []
            row["need_blueprints"] = 1
            row["bound_capacity"] = 0
            row["line_levels"] = []

    from services.industry.plan_category import category_for_activity, load_category_map

    rows_needing_lookup = [r for r in rows if not str(r.get("activity") or "").strip() and r.get("blueprint_type_id")]
    cat_map: dict[int, str] = {}
    if rows_needing_lookup:
        bp_ids = [int(r["blueprint_type_id"]) for r in rows_needing_lookup]
        with _get_container().db.connect("bp") as bp_conn:
            cat_map = load_category_map(bp_conn, bp_ids)
    for row in rows:
        act = str(row.get("activity") or "").strip()
        if act:
            row["category"] = category_for_activity(act)
        else:
            row["category"] = cat_map.get(int(row.get("blueprint_type_id") or 0), "manufacturing")
        if row.get("decryptor_type_id"):
            from domain.research import get_decryptor

            d = get_decryptor(row.get("decryptor_type_id"))
            row["decryptor_name"] = d.name if d else ""

    enrich_plan_hangar_names(rows, hangar_names)
    return rows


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
    """
    gids = {_plan_group(r) for r in rows}
    gids.discard(0)
    if not gids or service is None:
        return

    sorted_gids = sorted(gids)
    try:
        with _get_container().db.connect("user") as conn:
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
        log.exception("读拆解组计划行失败，「自制成本/件」按市价口径")
        return

    seen = {int(r.get("id") or 0) for r in rows}
    all_rows = list(rows) + [r for r in group_rows if int(r.get("id") or 0) not in seen]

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
            service = _get_container().scoring_service()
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
            log.exception("批量算「自制成本/件」失败，本列留空")
    for row in rows:
        row["make_cost"] = cost_map.get(int(row.get("product_type_id") or 0))

    try:
        _attach_group_make_costs(rows, service, price_type=price_type, mat_mult=mat_mult, ps=ps)
    except Exception:
        log.exception("拆解母项「自制成本/件」折算失败，母项沿用市价口径")
    return rows
