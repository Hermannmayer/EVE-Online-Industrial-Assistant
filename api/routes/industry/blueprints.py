"""蓝图绑定、齐套审计、排线复用、拆解与子项并行路由。"""

from __future__ import annotations

import math
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.constants import (
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    PLAN_TERMINAL_STATUSES,
)
from core.container import get_container
from core.logger import log
from services.industry import (
    bp_flow_planner,
    industry_dialog_queries,
    plan_execution,
    plan_job_kinds,
    plan_rebuild,
    plan_service,
    research_plans,
)
from services.infra import name_resolver, user_settings
from services.infra.event_bus import EVENT_PLANS_CHANGED, get_event_bus

from .._i18n_text import text as t
from .schemas import (
    _BIG_INFINITY,
    BlueprintBindingRequest,
    ChildParallelApplyRequest,
    ChildParallelPreviewRequest,
    ScheduleLinesRequest,
    _bp_empty_kind_text,
    _bp_need_kind_text,
    _collect_group_plans_for_ids,
    _load_plan_or_404,
    _recalculate_active_plans,
)

router = APIRouter()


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


@router.get("/plans/blueprint-audit")
def get_blueprint_audit(mother_plan_id: int | None = Query(default=None)) -> dict[str, Any]:
    """扫描待产活跃计划（可选按母项过滤），返回蓝图齐套汇总、流程缺口与单图上限。"""
    c = get_container()
    all_plans = plan_service.load_plans("全部")
    plans = [p for p in all_plans if str(p.get("status") or "").lower() == PLAN_STATUS_PENDING and p.get("id")]
    if mother_plan_id is not None and mother_plan_id > 0:
        mother = next((p for p in all_plans if int(p.get("id") or 0) == int(mother_plan_id)), None)
        if mother is not None:
            mgid = int(mother.get("group_number") or 0)
            filtered: list[dict[str, Any]] = []
            for p in plans:
                pid_i = int(p["id"])
                if pid_i == int(mother_plan_id):
                    filtered.append(p)
                    continue
                src_raw = str(p.get("source_mother_ids") or "")
                srcs = {int(x) for x in src_raw.split(",") if x.strip().isdigit()}
                if int(mother_plan_id) in srcs or (mgid > 0 and int(p.get("group_number") or 0) == mgid):
                    filtered.append(p)
            plans = filtered
        else:
            plans = []
    ready_count = 0
    auto_fixable_count = 0
    short_items: list[dict[str, Any]] = []
    for p in plans:
        pid = int(p["id"])
        state = plan_execution.get_plan_binding_state(pid)
        bound_ids = list(state.get("bound") or [])
        bound_count = len(bound_ids)
        bound_runs = int(state.get("total_bound_runs") or 0)
        need_count = max(1, int(state.get("need") or p.get("parallels") or 1))
        total_runs_needed = max(
            1, int(state.get("total_runs_needed") or (int(p.get("runs") or 1) * max(1, int(p.get("parallels") or 1))))
        )
        missing_runs = int(state.get("missing_runs") or 0)
        if bool(state.get("ready", bound_count >= need_count and missing_runs == 0)):
            ready_count += 1
            continue
        short_count = max(0, need_count - bound_count)
        act = plan_job_kinds.normalize(p.get("activity"))
        bp_data = industry_dialog_queries.get_blueprint_picker_data(c.db, p)
        max_lim = bp_flow_planner.get_blueprint_max_limit(
            c.db, int(bp_data["type_id"]) if bp_data.get("type_id") else None, act
        )
        eff_lim = max_lim if max_lim > 0 else total_runs_needed
        missing_full_copies = math.ceil(missing_runs / eff_lim) if missing_runs > 0 else 0
        free_cnt, occ_cnt, has_bpo = _count_free_blueprints(c.db, p, exclude_plan_id=pid)
        avail_effective = max(free_cnt, 999) if has_bpo else max(0, free_cnt - bound_count)
        can_auto_fix = avail_effective >= max(1, short_count)
        if can_auto_fix:
            auto_fixable_count += 1
        total_avail = bound_count + avail_effective if not has_bpo else need_count
        can_reduce = act in ("manufacturing", "reaction") and 1 <= total_avail < need_count
        short_items.append(
            {
                "plan_id": pid,
                "product_type_id": int(p.get("product_type_id") or 0),
                "product_name": str(p.get("product_name") or pid),
                "bp_name": str(p.get("bp_name") or p.get("product_name") or ""),
                "activity": act,
                "is_child": int(p.get("sub_level") or p.get("child_level") or 0) > 0,
                "group_number": int(p.get("group_number") or 0),
                "parallels": int(p.get("parallels") or 1),
                "runs": int(p.get("runs") or 1),
                "calculated_time": int(p.get("calculated_time") or 0),
                "bound_count": bound_count,
                "need_count": need_count,
                "short_count": short_count,
                "max_production_limit": max_lim,
                "total_runs_needed": total_runs_needed,
                "bound_runs": bound_runs,
                "missing_runs": missing_runs,
                "missing_full_copies": missing_full_copies,
                "avail_free_count": 999 if has_bpo else avail_effective,
                "has_bpo": has_bpo,
                "occupied_other_count": occ_cnt,
                "can_auto_fix": can_auto_fix,
                "can_reduce_parallels": can_reduce,
                "suggested_parallels": min(need_count, max(1, total_avail)),
            }
        )
    with c.db.connect("ref") as ref_conn:
        for name_key in ("product_name", "bp_name"):
            name_resolver.localize_stored_item_names(ref_conn, short_items, id_key="product_type_id", name_key=name_key)
    short_items.sort(key=lambda x: (0 if x["can_auto_fix"] else 1, -x["short_count"], -x["missing_runs"], x["plan_id"]))
    return {
        "total_plans": len(plans),
        "ready_count": ready_count,
        "auto_fixable_count": auto_fixable_count,
        "short_count": len(short_items),
        "mother_plan_id": mother_plan_id,
        "items": short_items,
    }


@router.get("/plans/{plan_id}/blueprints")
def get_plan_blueprint_options(plan_id: int) -> dict[str, Any]:
    """蓝图绑定选择器数据（按活动解析目标蓝图，标注已绑定与他计划冲突锁定）。"""
    plan = _load_plan_or_404(plan_id)
    c = get_container()
    runs = max(int(plan.get("runs") or 1), 1)
    state = plan_execution.get_plan_binding_state(plan_id)
    bound_ids = [int(x) for x in (state.get("bound") or [])]
    bound_set = set(bound_ids)
    need = max(int(state.get("need") or plan.get("parallels") or 1), 1)
    db_runs = max(int(state.get("runs") or runs), 1)

    rule = plan_job_kinds.input_blueprint_rule(plan.get("activity"))
    kind_label = _bp_need_kind_text(rule)
    empty_kind_label = _bp_empty_kind_text(rule)

    data = industry_dialog_queries.get_blueprint_picker_data(c.db, plan)
    bp_tid = data.get("type_id")
    bp_name = str(data.get("name") or "")
    is_blueprint = bool(data.get("is_blueprint", True))
    lang = name_resolver.current_item_language()
    if bp_tid is not None:
        with c.db.connect("ref") as ref_conn:
            resolved_bp_name = name_resolver.resolve_item_display_names_batch(
                ref_conn, [int(bp_tid)], language=lang
            ).get(int(bp_tid), "")
        if resolved_bp_name and resolved_bp_name != str(bp_tid):
            bp_name = resolved_bp_name

    empty_hint = ""
    if bp_tid is None:
        act = plan.get("activity") or "manufacturing"
        empty_hint = t(
            f"解析不出该计划要绑的输入蓝图（活动：{act}）—— 蓝图库里没有对应的配方行",
            f"Cannot resolve the input blueprint to bind for this plan (activity: {act}) — "
            "the blueprint database has no matching recipe row",
        )
    elif not is_blueprint:
        empty_hint = t(
            f"该作业的输入是「{bp_name}」，不是蓝图（T3 发明的输入是古遗物），无法在蓝图库里绑定",
            f'This job\'s input is "{bp_name}", not a blueprint (T3 invention uses relics as input), '
            "so it cannot be bound in the blueprint library",
        )

    raw_options = list(data.get("options") or []) if (bp_tid is not None and is_blueprint) else []
    occupied_owners = _get_occupied_blueprint_owners(c.db, exclude_plan_id=plan_id) if raw_options else {}
    occupied_others = set(occupied_owners)
    if bp_tid is not None and is_blueprint and not raw_options:
        empty_hint = t(
            f"库存里没有「{bp_name}」{empty_kind_label}。可在蓝图管理里从游戏粘贴导入。",
            f'"{bp_name}"{empty_kind_label} is not in the blueprint inventory. '
            "Import it from the game via paste in Blueprint Management.",
        )

    plan_act = plan_job_kinds.normalize(plan.get("activity"))
    max_limit = (
        bp_flow_planner.get_blueprint_max_limit(c.db, int(bp_tid) if bp_tid else None, plan_act) if is_blueprint else 0
    )
    total_runs_needed = max(1, db_runs * max(1, int(plan.get("parallels") or 1)))
    runs_map = dict(state.get("runs_map") or {})
    unit_sec = (
        (float(plan.get("calculated_time") or 0.0) / max(1, db_runs))
        if float(plan.get("calculated_time") or 0.0) > 0
        else 60.0
    )
    max_avail_bpc = max(
        (int(o.get("available_runs") or 0) for o in raw_options if not o.get("is_bpo")),
        default=0,
    )

    options: list[dict[str, Any]] = []
    for opt in raw_options:
        oid = int(opt["id"])
        is_bpo = bool(opt.get("is_bpo"))
        avail_raw = opt.get("available_runs")
        avail_int = _BIG_INFINITY if is_bpo else int(avail_raw or 0)
        runs_short = (not is_bpo) and (avail_int < db_runs)
        is_bound = oid in bound_set
        occupied_other = bool((opt.get("occupied") or oid in occupied_others) and not is_bound and not is_bpo)
        owner = occupied_owners.get(oid) if occupied_other else None
        owner_status = str(owner["status"]) if owner else ""
        can_reclaim = bool(occupied_other and owner and owner_status == PLAN_STATUS_PENDING)
        is_tiny = (not is_bpo) and bp_flow_planner.is_tiny_scrap_bpc(
            avail_int,
            total_needed_runs=total_runs_needed,
            unit_sec=unit_sec,
            has_larger_alt=(max_avail_bpc > avail_int or any(o.get("is_bpo") for o in raw_options)),
        )
        if occupied_other:
            status_text, status_token = t("占用中", "Occupied"), "TEXT_SECONDARY"
        elif runs_short:
            status_text, status_token = t("流程不足", "Not enough runs"), "ACCENT_ORANGE"
        else:
            status_text, status_token = t("可用", "Available"), "TEXT_PRIMARY"
        options.append(
            {
                "id": oid,
                "is_bpo": is_bpo,
                "type_label": t("原图", "Original") if is_bpo else t("拷贝", "Copy"),
                "me_level": int(opt.get("me_level") or 0),
                "te_level": int(opt.get("te_level") or 0),
                "available_runs": None if is_bpo else avail_int,
                "available_runs_text": t("无限", "Unlimited") if is_bpo else f"{avail_int:,}",
                "runs_used": runs_map.get(oid) if is_bound else None,
                "is_tiny_scrap": is_tiny,
                "hangar_id": opt.get("hangar_id"),
                "hangar_name": str(opt.get("hangar_name") or ""),
                "bound": is_bound,
                "occupied": occupied_other,
                "occupied_by_plan_id": int(owner["plan_id"]) if owner else None,
                "occupied_by_name": str(owner["product_name"]) if owner else "",
                "occupied_by_status": owner_status,
                "can_reclaim": can_reclaim,
                "disabled": occupied_other and not can_reclaim,
                "runs_short": runs_short,
                "status": status_text,
                "status_token": status_token,
            }
        )

    plan_act = plan_job_kinds.normalize(plan.get("activity"))
    can_invent = False
    t1_bp_id: int | None = None
    t1_bp_name = ""
    if bp_tid and is_blueprint:
        try:
            with c.db.connect("bp", "ref") as bconn:
                if plan_act == "manufacturing":
                    inv_src = research_plans.resolve_invention_source(bconn, int(bp_tid))
                    if inv_src is not None:
                        can_invent = True
                        t1_bp_id = int(inv_src["t1_blueprint_type_id"])
                        t1_bp_name = name_resolver.resolve_item_display_names_batch(
                            bconn, [t1_bp_id], language=lang
                        ).get(t1_bp_id, str(inv_src["t1_name"]))
                elif plan_act == "invention":
                    t1_bp_id = int(bp_tid)
                    t1_bp_name = bp_name
        except Exception:
            log.debug("解析蓝图前置来源失败 bp=%s", bp_tid, exc_info=True)

    return {
        "plan_id": plan_id,
        "activity": plan_act,
        "blueprint_type_id": bp_tid,
        "name": bp_name if lang == "en-US" else name_resolver.normalize_blueprint_zh_name(bp_name),
        "is_blueprint": is_blueprint,
        "kind_label": kind_label,
        "need": need,
        "runs": db_runs,
        "max_production_limit": max_limit,
        "total_runs_needed": total_runs_needed,
        "total_bound_runs": int(state.get("total_bound_runs") or 0),
        "missing_runs": int(state.get("missing_runs") or 0),
        "has_bpo": bool(state.get("has_bpo")),
        "bp_ready": bool(state.get("ready")),
        "bound_ids": bound_ids,
        "capacity": int(state.get("capacity") or 0),
        "empty_hint": empty_hint,
        "can_invent": can_invent,
        "t1_blueprint_type_id": t1_bp_id,
        "t1_blueprint_name": (t1_bp_name if lang == "en-US" else name_resolver.normalize_blueprint_zh_name(t1_bp_name)),
        "options": options,
    }


@router.put("/plans/{plan_id}/blueprints")
def save_plan_blueprint_bindings(plan_id: int, body: BlueprintBindingRequest) -> dict[str, Any]:
    """全量替换计划绑定蓝图并发布事件；支持从待产计划抢占改绑及勾选 K 张自动拆为 K 线。"""
    plan = _load_plan_or_404(plan_id)
    c = get_container()
    cleaned_ids = list(dict.fromkeys(int(bid) for bid in body.blueprint_ids if int(bid) > 0))
    runs_by_bp_int: dict[int, int] | None = None
    if body.runs_by_bp:
        runs_by_bp_int = {}
        for k, v in body.runs_by_bp.items():
            try:
                if int(k) > 0 and int(v) > 0:
                    runs_by_bp_int[int(k)] = int(v)
            except (TypeError, ValueError):
                continue

    if cleaned_ids:
        cur_runs = max(1, int(plan.get("runs") or 1))
        cur_par = max(1, int(plan.get("parallels") or 1))
        cur_calc_sec = int(plan.get("calculated_time") or 0)
        total_runs = max(1, cur_runs * cur_par)
        unit_sec = (float(cur_calc_sec) / cur_runs) if cur_calc_sec > 0 else 0.0
        pending_plan_update: tuple[int, int, int] | None = None
        if (
            body.sync_parallels
            and str(plan.get("status") or "").lower() not in PLAN_RUNNING_STATUSES
            and len(cleaned_ids) != cur_par
        ):
            new_p, new_runs, auto_runs_map = bp_flow_planner.allocate_runs_across_selected_blueprints(
                c.db, plan, cleaned_ids, total_runs
            )
            bottleneck_runs = max(auto_runs_map.values()) if auto_runs_map else new_runs
            new_calc_sec = max(1, int(round(unit_sec * bottleneck_runs))) if unit_sec > 0 else cur_calc_sec
            pending_plan_update = (new_p, new_runs, new_calc_sec)
            if not runs_by_bp_int:
                runs_by_bp_int = auto_runs_map
        elif not runs_by_bp_int:
            _, _, auto_runs_map = bp_flow_planner.allocate_runs_across_selected_blueprints(
                c.db, plan, cleaned_ids, total_runs
            )
            runs_by_bp_int = auto_runs_map
    else:
        pending_plan_update = None

    reclaimed_from: list[int] = []
    with c.db.write_transaction("user") as conn:
        if body.force_reclaim and cleaned_ids:
            ph_bp = ",".join("?" for _ in cleaned_ids)
            ph_term = ",".join("?" for _ in PLAN_TERMINAL_STATUSES)
            conflicts = conn.execute(
                "SELECT b.plan_id, b.blueprint_id, COALESCE(pp.status, 'pending'), COALESCE(ub.is_bpo, 0) "
                "FROM plan_blueprint_bindings b "
                "JOIN production_plans pp ON pp.id = b.plan_id "
                "LEFT JOIN user_blueprints ub ON ub.id = b.blueprint_id "
                f"WHERE b.blueprint_id IN ({ph_bp}) AND b.plan_id <> ? "
                f"AND pp.status NOT IN ({ph_term})",
                (*cleaned_ids, plan_id, *PLAN_TERMINAL_STATUSES),
            ).fetchall()
            for owner_pid, _bid, owner_st, is_bpo in conflicts:
                if bool(is_bpo):
                    continue
                if str(owner_st or "").lower() in PLAN_RUNNING_STATUSES:
                    raise HTTPException(
                        status_code=409,
                        detail=t(
                            f"蓝图正被在产计划 #{owner_pid} 占用，无法抢占",
                            f"Blueprint is in use by running plan #{owner_pid}; cannot reclaim it",
                        ),
                    )
            victim_pids: set[int] = set()
            for owner_pid, bid, _owner_st, is_bpo in conflicts:
                if bool(is_bpo):
                    continue
                conn.execute(
                    "DELETE FROM plan_blueprint_bindings WHERE plan_id = ? AND blueprint_id = ?",
                    (int(owner_pid), int(bid)),
                )
                victim_pids.add(int(owner_pid))
            for vpid in victim_pids:
                rem = conn.execute(
                    "SELECT blueprint_id FROM plan_blueprint_bindings WHERE plan_id = ? LIMIT 1",
                    (vpid,),
                ).fetchone()
                conn.execute(
                    "UPDATE production_plans SET assigned_blueprint_id = ? WHERE id = ?",
                    (int(rem[0]) if rem else None, vpid),
                )
            reclaimed_from = sorted(victim_pids)
        if pending_plan_update is not None:
            conn.execute(
                "UPDATE production_plans SET parallels = ?, runs = ?, calculated_time = ? WHERE id = ?",
                (*pending_plan_update, plan_id),
            )
        ok = plan_execution.bind_blueprints(plan_id, cleaned_ids, runs_by_bp=runs_by_bp_int, conn=conn)
        if not ok:
            raise HTTPException(
                status_code=409,
                detail=t(
                    "所选蓝图刚被其他活跃计划占用，请刷新后重新选择",
                    "The selected blueprint was just taken by another active plan; refresh and select again",
                ),
            )
    try:
        _recalculate_active_plans(c.db)
    except Exception:
        log.debug("绑定蓝图后重算计划利润率失败 plan_id=%s", plan_id, exc_info=True)
    state = plan_execution.get_plan_binding_state(plan_id)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {
            "action": "bind_blueprints",
            "plan_id": plan_id,
            "bound_ids": state.get("bound") or [],
            "reclaimed_from": reclaimed_from,
        },
    )
    return {
        "ok": True,
        "plan_id": plan_id,
        "bound_ids": list(state.get("bound") or []),
        "need": int(state.get("need") or 1),
        "capacity": int(state.get("capacity") or 0),
        "reclaimed_from": reclaimed_from,
        "plan": _load_plan_or_404(plan_id),
    }


@router.post("/plans/{plan_id}/schedule-lines")
def schedule_plan_lines(plan_id: int, body: ScheduleLinesRequest) -> dict[str, Any]:
    """按手动并行数、库存蓝图份数或目标工期拆线（保持总流程守恒，可选自动绑图）。"""
    plan = _load_plan_or_404(plan_id)
    st = str(plan.get("status") or "").lower()
    if st in PLAN_RUNNING_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=t("在产计划不可调整并行线数", "Running plans cannot change their parallelism"),
        )
    c = get_container()
    cur_runs = max(1, int(plan.get("runs") or 1))
    cur_par = max(1, int(plan.get("parallels") or 1))
    cur_calc_sec = int(plan.get("calculated_time") or 0)
    total_runs = max(1, cur_runs * cur_par)
    unit_sec = (float(cur_calc_sec) / cur_runs) if cur_calc_sec > 0 else 0.0

    alloc_res: dict[str, Any] | None = None
    act_norm = plan_job_kinds.normalize(plan.get("activity"))
    bp_data_chk = industry_dialog_queries.get_blueprint_picker_data(c.db, plan)
    max_limit = bp_flow_planner.get_blueprint_max_limit(
        c.db, int(bp_data_chk["type_id"]) if bp_data_chk.get("type_id") else None, act_norm
    )
    max_bpc_runs = max(
        (int(o.get("available_runs") or 0) for o in (bp_data_chk.get("options") or []) if not o.get("is_bpo")),
        default=0,
    )
    effective_max_runs = max(max_limit, max_bpc_runs)
    has_bpo_free = any(bool(o.get("is_bpo")) for o in (bp_data_chk.get("options") or []))

    if body.mode == "manual":
        new_p = max(1, min(total_runs, int(body.parallels or cur_par)))
        new_runs = int(body.runs) if (body.runs and int(body.runs) > 0) else max(1, math.ceil(total_runs / new_p))
        if not has_bpo_free and effective_max_runs > 0 and new_runs > effective_max_runs:
            new_p = max(new_p, math.ceil(total_runs / effective_max_runs))
            new_runs = max(1, math.ceil(total_runs / new_p))
    elif body.mode == "by_hours":
        hrs = float(
            body.target_hours if body.target_hours is not None else (user_settings.get_target_child_hours() or 24.0)
        )
        if hrs <= 0 or unit_sec <= 0:
            new_p = 1
        else:
            new_p = max(1, min(total_runs, math.ceil((unit_sec * total_runs) / (hrs * 3600.0))))
        if not has_bpo_free and effective_max_runs > 0:
            new_p = max(new_p, math.ceil(total_runs / effective_max_runs))
        new_runs = max(1, math.ceil(total_runs / new_p))
    else:
        hrs = float(body.target_hours if body.target_hours is not None else user_settings.get_target_child_hours())
        alloc_res = bp_flow_planner.plan_blueprint_flow_allocation(
            c.db,
            plan,
            total_runs=total_runs,
            unit_sec=unit_sec,
            target_hours=hrs,
            exclude_plan_id=plan_id,
        )
        new_p = int(alloc_res["parallels"])
        new_runs = int(alloc_res["runs"])

    time_runs = int(alloc_res.get("bottleneck_runs") or new_runs) if alloc_res else new_runs
    new_calc_sec = max(1, int(round(unit_sec * time_runs))) if unit_sec > 0 else cur_calc_sec
    with c.db.connect("user") as conn:
        conn.execute(
            "UPDATE production_plans SET parallels = ?, runs = ?, calculated_time = ? WHERE id = ?",
            (new_p, new_runs, new_calc_sec, plan_id),
        )
    if body.auto_bind:
        if alloc_res and alloc_res.get("runs_by_bp"):
            bp_ids = [int(a["id"]) for a in alloc_res["allocations"]]
            plan_execution.bind_blueprints(plan_id, bp_ids, runs_by_bp=alloc_res["runs_by_bp"])
        else:
            try:
                plan_execution.resync_plan_bindings(plan_id)
            except Exception:
                try:
                    plan_execution.ensure_plan_auto_bind(plan_id)
                except Exception:
                    log.debug("排线后自动绑图失败 plan_id=%s", plan_id, exc_info=True)
    try:
        _recalculate_active_plans(c.db)
    except Exception:
        log.debug("排线后重算计划利润率失败 plan_id=%s", plan_id, exc_info=True)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "schedule_lines", "plan_id": plan_id, "parallels": new_p, "runs": new_runs},
    )
    return {
        "ok": True,
        "plan_id": plan_id,
        "parallels": new_p,
        "runs": new_runs,
        "calculated_time": new_calc_sec,
        "max_production_limit": max_limit,
        "bound_runs": int(alloc_res["bound_runs"]) if alloc_res else None,
        "missing_runs": int(alloc_res["missing_runs"]) if alloc_res else None,
        "skipped_tiny_count": int(alloc_res["skipped_tiny_count"]) if alloc_res else 0,
        "plan": _load_plan_or_404(plan_id),
    }


def _estimate_decompose_line_summary(
    mother: dict[str, Any], line: dict[str, Any], ps: dict[str, Any]
) -> tuple[float | None, float | None]:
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


@router.post("/plans/{plan_id}/child-parallel/preview")
def preview_child_parallel(plan_id: int, body: ChildParallelPreviewRequest | None = None) -> dict[str, Any]:
    """按子项净缺口与目标并行上限预览子项并行配置（支持多选 plan_ids 聚合同组，在产行锁定只读）。"""
    _load_plan_or_404(plan_id)
    req = body or ChildParallelPreviewRequest()
    target_ids = list(dict.fromkeys([plan_id, *(int(x) for x in req.plan_ids if int(x) > 0)]))
    all_plans = plan_service.load_plans("全部")
    parents, children = _collect_group_plans_for_ids(all_plans, target_ids)
    if not children:
        return {"plan_id": plan_id, "rows": [], "can_accept": True, "count": 0}
    overrides = {int(o.plan_id): int(o.parallels) for o in req.overrides}
    rows, can_accept = _build_child_parallel_rows(parents, children, overrides)
    return {"plan_id": plan_id, "rows": rows, "can_accept": can_accept, "count": len(rows)}


@router.post("/plans/{plan_id}/child-parallel/apply")
def apply_child_parallel(plan_id: int, body: ChildParallelApplyRequest) -> dict[str, Any]:
    """应用子项并行配置：支持多选 plan_ids 聚合同组，在产行锁定跳过，其余行写回 parallels 与 runs。"""
    _load_plan_or_404(plan_id)
    target_ids = list(dict.fromkeys([plan_id, *(int(x) for x in body.plan_ids if int(x) > 0)]))
    all_plans = plan_service.load_plans("全部")
    parents, children = _collect_group_plans_for_ids(all_plans, target_ids)
    if not children:
        return {"ok": True, "updated": 0, "skipped_locked": []}
    overrides = {int(u.plan_id): int(u.parallels) for u in body.updates}
    rows, can_accept = _build_child_parallel_rows(parents, children, overrides)
    if not can_accept:
        raise HTTPException(
            status_code=400,
            detail=t(
                "存在可写子项产出不足，无法保存",
                "Some editable child plans still have insufficient output; cannot save",
            ),
        )
    updates: list[tuple[int, dict[str, Any]]] = []
    skipped_locked: list[int] = []
    for row in rows:
        if row["locked"]:
            skipped_locked.append(int(row["plan_id"]))
            continue
        updates.append((int(row["plan_id"]), {"parallels": int(row["parallels"]), "runs": int(row["runs"])}))
    if updates:
        get_container().plan_repo.update_batch(updates)
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "child_parallel", "plan_id": plan_id, "updated": len(updates)},
        )
    return {"ok": True, "updated": len(updates), "skipped_locked": skipped_locked, "rows": rows}


@router.post("/plans/auto-bind-all")
def auto_bind_all_plans() -> dict[str, Any]:
    """为所有活跃待产计划一键自动绑定库存中可用的最佳蓝图。"""
    plans = [
        p
        for p in plan_service.load_plans("全部")
        if str(p.get("status") or "").lower() == PLAN_STATUS_PENDING and p.get("id")
    ]
    bound_plans = 0
    for p in plans:
        pid = int(p["id"])
        try:
            if plan_execution.ensure_plan_auto_bind(pid):
                bound_plans += 1
        except Exception:
            log.debug("批量自动绑图失败 plan_id=%s", pid, exc_info=True)
    if bound_plans > 0:
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "auto_bind_all", "bound_plans": bound_plans})
    return {"ok": True, "bound_plans": bound_plans, "total_checked": len(plans)}
