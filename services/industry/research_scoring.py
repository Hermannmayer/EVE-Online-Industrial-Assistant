"""科研作业（拷贝、发明、ME/TE 研究）评分指标编排与辅助查询。"""

from __future__ import annotations

from typing import Any

from core.logger import log
from domain.formulas import calc_eiv
from domain.research import (
    ACTIVITY_COPYING,
    ACTIVITY_INVENTION,
    ACTIVITY_RESEARCH_ME,
    ACTIVITY_RESEARCH_TE,
    ADV_INDUSTRY_TIME_SKILL,
    MATERIAL_ACTIVITY,
    METALLURGY_TIME_SKILL,
    RESEARCH_PROCESS_TIME_VALUE_RATE,
    RESEARCH_TIME_SKILL,
    SCIENCE_TIME_SKILL,
    copy_job_runs,
    get_decryptor,
    research_level_base_delta,
    research_level_time_seconds,
    science_job_time,
    te_percent_to_level,
)
from services.industry.invention_source import max_production_limit_column
from services.industry.plan_metrics import (
    copying_plan_cost,
    invention_plan_cost,
    research_plan_cost,
)
from services.industry.research_plans import invention_base_runs
from services.infra.name_resolver import resolve_item_names_batch
from services.storage.blueprint_reader import get_blueprint_type_for_product


def _empty_plan_metrics() -> dict:
    """计划指标的零值骨架（键与制造路径一致，供失败分支直接返回）。"""
    return {
        "material_cost": 0,
        "profit": 0,
        "margin": 0,
        "score": 0,
        "iskph": 0,
        "calculated_time": 0,
        "daily_output": 0,
        "revenue": 0,
        "fees": 0,
        "materials": [],
        "revenue_per_run": 0,
        "fees_per_run": 0,
    }


def _resolve_blueprint_for_product(db, product_type_id) -> int:
    """按产物 type_id 反查制造蓝图；缺失或异常时返回 0。"""
    if not product_type_id:
        return 0
    try:
        with db.connect("ref", "bp") as conn:
            bp_id = get_blueprint_type_for_product(conn, int(product_type_id), "manufacturing")
        return int(bp_id) if bp_id else 0
    except Exception:
        log.debug("反查蓝图失败 product=%s", product_type_id, exc_info=True)
        return 0


def materials_with_names(db, mats: list[tuple[int, int]], prices: dict[int, float]) -> list[dict]:
    """将 [(type_id, qty)] 与单价映射组装为含名称的材料明细列表。"""
    pairs = [(int(mid), int(qty)) for mid, qty in mats if mid]
    if not pairs:
        return []
    names: dict[int, str] = {}
    try:
        with db.connect("ref") as conn:
            names = resolve_item_names_batch(conn, [mid for mid, _q in pairs])
    except Exception:
        log.debug("科研材料名称解析失败", exc_info=True)
    return [
        {
            "type_id": mid,
            "name": names.get(mid, str(mid)),
            "qty": qty,
            "unit_price": float(prices.get(mid, 0.0)),
        }
        for mid, qty in pairs
    ]


def research_skill_levels(conn, blueprint_type_id: int, activity: str, skills: dict) -> tuple[int, int, int, str]:
    """从 blueprint_skills 解析活动技能要求并读取角色等级。

    Returns:
        (科学1等级, 科学2等级, 加密等级, 说明文本)
    """
    rows = conn.execute(
        "SELECT bs.skill_type_id, i.zh_name, i.en_name FROM blueprint_skills bs "
        "LEFT JOIN ref.item i ON i.type_id = bs.skill_type_id "
        "WHERE bs.blueprint_type_id = ? AND bs.activity = ? ORDER BY bs.skill_type_id",
        (blueprint_type_id, activity),
    ).fetchall()
    science: list[tuple[int, str]] = []
    encryption: tuple[int, str] | None = None
    for sid, zh, en in rows:
        name = zh or en or str(sid)
        if "加密技术原理" in name or "Encryption" in (en or ""):
            if encryption is None:
                encryption = (int(sid), name)
        else:
            science.append((int(sid), name))

    def _lv(name: str) -> int:
        return int(skills.get(name, 0) or 0)

    s1 = _lv(science[0][1]) if len(science) > 0 else 0
    s2 = _lv(science[1][1]) if len(science) > 1 else 0
    enc = _lv(encryption[1]) if encryption else 0
    parts = []
    if len(science) > 0:
        parts.append(f"{science[0][1]} L{s1}")
    if len(science) > 1:
        parts.append(f"{science[1][1]} L{s2}")
    if encryption:
        parts.append(f"{encryption[1]} L{enc}")
    return s1, s2, enc, " / ".join(parts)


def _estimate_downstream_t2_metrics(
    db,
    t2_blueprint_type_id: int,
    *,
    output_me: int,
    output_te: int,
    mat_hub: str,
    sell_hub: str,
    price_type_mat: str,
    price_type_prod: str,
    system_id: int | None,
    char_config: dict,
    bpc_unit_cost: float,
    expected_runs: float,
    fac_tax: float,
    mfg_calc_fn: Any = None,
    mat_hangar_id: int | None = None,
) -> dict:
    """估算发明产出 T2 蓝图对应的下游单流程制造收益（已扣减本次发明分摊费）。"""
    empty = {
        "downstream_available": False,
        "downstream_product_type_id": 0,
        "downstream_product_name": "",
        "downstream_revenue_per_run": 0.0,
        "downstream_mfg_cost_per_run": 0.0,
        "expected_net_profit_per_run": 0.0,
        "expected_total_profit": 0.0,
        "expected_margin_pct": 0.0,
        "output_me": int(output_me),
        "output_te": int(output_te),
    }
    if not t2_blueprint_type_id:
        return empty
    try:
        with db.connect("bp", "ref") as conn:
            row = conn.execute(
                "SELECT bp.product_type_id, COALESCE(i.zh_name, i.en_name, '') "
                "FROM blueprint_products bp "
                "LEFT JOIN ref.item i ON i.type_id = bp.product_type_id "
                "WHERE bp.activity = 'manufacturing' AND bp.blueprint_type_id = ? LIMIT 1",
                (int(t2_blueprint_type_id),),
            ).fetchone()
    except Exception:
        log.debug("反查发明下游制造产物失败 t2_bp=%s", t2_blueprint_type_id, exc_info=True)
        return empty
    if not row or not row[0]:
        return empty
    prod_id = int(row[0])
    prod_name = str(row[1] or prod_id)
    try:
        if mfg_calc_fn is None:
            return empty
        mfg = mfg_calc_fn(
            {
                "product_type_id": prod_id,
                "blueprint_type_id": int(t2_blueprint_type_id),
                "activity": "manufacturing",
                "me_level": int(output_me),
                "te_level": int(output_te),
                "runs": 1,
                "parallels": 1,
                "solar_system_id": system_id,
                "facility_tax": fac_tax,
                "mat_hangar_id": mat_hangar_id,
            },
            char_config or {},
            mat_hub=mat_hub,
            sell_hub=sell_hub,
            price_type_mat=price_type_mat,
            price_type_prod=price_type_prod,
            system_id=system_id,
        )
    except Exception:
        log.debug("估算发明下游 T2 制造收益失败 prod=%s", prod_id, exc_info=True)
        return {
            **empty,
            "downstream_product_type_id": prod_id,
            "downstream_product_name": prod_name,
        }
    rev = float(mfg.get("revenue_per_run") or mfg.get("revenue") or 0.0)
    mat_c = float(mfg.get("material_cost") or 0.0)
    fees_c = float(mfg.get("fees_per_run") or mfg.get("fees") or 0.0)
    mfg_cost = mat_c + fees_c
    if rev <= 0 or mfg_cost <= 0:
        return {
            **empty,
            "downstream_product_type_id": prod_id,
            "downstream_product_name": prod_name,
            "downstream_revenue_per_run": round(rev, 2),
            "downstream_mfg_cost_per_run": round(mfg_cost, 2),
        }
    net_per_run = rev - mfg_cost - float(bpc_unit_cost)
    denom = mfg_cost + float(bpc_unit_cost)
    margin_pct = round(net_per_run / denom * 100.0, 2) if denom > 0 else 0.0
    total_profit = round(net_per_run * max(0.0, float(expected_runs)), 2)
    return {
        "downstream_available": True,
        "downstream_product_type_id": prod_id,
        "downstream_product_name": prod_name,
        "downstream_revenue_per_run": round(rev, 2),
        "downstream_mfg_cost_per_run": round(mfg_cost, 2),
        "expected_net_profit_per_run": round(net_per_run, 2),
        "expected_total_profit": total_profit,
        "expected_margin_pct": margin_pct,
        "output_me": int(output_me),
        "output_te": int(output_te),
    }


def calculate_research_metrics(
    plan_data: dict,
    char_config: dict,
    *,
    activity: str,
    mat_hub: str,
    sell_hub: str,
    price_type_mat: str,
    price_type_prod: str,
    system_id: int | None,
    effective_system_id: int | None,
    structure_cost_mult: float,
    structure_time_mod: float,
    fac_tax: float,
    runs: int,
    parallels: int,
    mfg_calc_fn: Any = None,
) -> dict:
    """计算拷贝/发明/研究作业的计划指标（查蓝图/SDE 后调用 services.industry.plan_metrics 纯函数）。

    契约:
        - product_type_id 恒为产物蓝图 type_id；blueprint_type_id 为输入蓝图
          （发明为 T1 蓝图，拷贝/研究为同一张蓝图）。
        - runs: 发明=每线尝试次数，拷贝=每份拷贝流程，研究=目标等级。
        - parallels: 发明=并行作业数，拷贝=产出份数，其余按 1 计。
        - decryptor_type_id / success_rate / actual_output_runs 仅发明使用。
    """
    from core.container import get_container
    from repositories.market_repository import MarketRepository

    empty = _empty_plan_metrics()
    db = get_container().db
    blueprint_type_id = int(plan_data.get("blueprint_type_id") or 0)
    if not blueprint_type_id:
        blueprint_type_id = _resolve_blueprint_for_product(db, plan_data.get("product_type_id"))
    if not blueprint_type_id:
        empty["status"] = "no_blueprint"
        return empty

    skills = (char_config or {}).get("skills", {}) or {}
    decryptor = get_decryptor(plan_data.get("decryptor_type_id")) if activity == ACTIVITY_INVENTION else None

    bp_materials: list[tuple[int, int]] = []
    manu_materials: list[tuple[int, int]] = []
    base_time = 0
    max_production_limit = 0
    base_probability = 0.0
    input_bp_type_id = blueprint_type_id
    s1 = s2 = enc = 0
    skill_note = ""

    with db.connect("bp", "ref") as conn:
        mat_act = MATERIAL_ACTIVITY.get(activity, activity)
        bp_materials = [
            (int(r[0]), int(r[1] or 0))
            for r in conn.execute(
                "SELECT material_type_id, quantity FROM blueprint_materials "
                "WHERE blueprint_type_id = ? AND activity = ?",
                (blueprint_type_id, mat_act),
            ).fetchall()
        ]
        manu_materials = [
            (int(r[0]), int(r[1] or 0))
            for r in conn.execute(
                "SELECT material_type_id, quantity FROM blueprint_materials "
                "WHERE blueprint_type_id = ? AND activity = 'manufacturing'",
                (blueprint_type_id,),
            ).fetchall()
        ]
        limit_expr = max_production_limit_column(conn)
        _act_row = conn.execute(
            f"SELECT time, {limit_expr} FROM blueprint_activities WHERE blueprint_type_id = ? AND activity = ? LIMIT 1",
            (blueprint_type_id, activity),
        ).fetchone()
        if _act_row is None and activity in MATERIAL_ACTIVITY:
            _act_row = conn.execute(
                f"SELECT time, {limit_expr} FROM blueprint_activities "
                "WHERE blueprint_type_id = ? AND activity = ? LIMIT 1",
                (blueprint_type_id, MATERIAL_ACTIVITY[activity]),
            ).fetchone()
        base_time = int(_act_row[0] or 0) if _act_row else 0
        max_production_limit = int(_act_row[1] or 0) if _act_row else 0
        if activity == ACTIVITY_INVENTION:
            inv = conn.execute(
                "SELECT blueprint_type_id, probability FROM blueprint_products "
                "WHERE activity = 'invention' AND product_type_id = ? LIMIT 1",
                (blueprint_type_id,),
            ).fetchone()
            if not inv:
                empty["status"] = "no_blueprint"
                return empty
            ans = conn.execute(
                f"SELECT time, {limit_expr} FROM blueprint_activities "
                "WHERE blueprint_type_id = ? AND activity = 'invention' LIMIT 1",
                (int(inv[0]),),
            ).fetchone()
            if ans:
                base_time = int(ans[0] or 0)
                max_production_limit = int(ans[1] or 0)
            input_bp_type_id, base_probability = int(inv[0]), float(inv[1] or 0.0)
            bp_materials = [
                (int(r[0]), int(r[1] or 0))
                for r in conn.execute(
                    "SELECT material_type_id, quantity FROM blueprint_materials "
                    "WHERE blueprint_type_id = ? AND activity = 'invention'",
                    (input_bp_type_id,),
                ).fetchall()
            ]
            max_production_limit = invention_base_runs(conn, blueprint_type_id, input_bp_type_id)
            s1, s2, enc, skill_note = research_skill_levels(conn, input_bp_type_id, "invention", skills)

    from core.constants import TRADE_HUB_IDS

    mat_region_id = TRADE_HUB_IDS.get(mat_hub, TRADE_HUB_IDS["Jita"])
    prices: dict[int, float] = {}
    eiv_prices: dict[int, float] = {}
    mat_ids = {mid for mid, _q in bp_materials if mid}
    mat_ids |= {mid for mid, _q in manu_materials if mid}
    if decryptor:
        mat_ids.add(decryptor.type_id)
    if mat_ids:
        with db.connect("mkt") as conn:
            for mid in mat_ids:
                row = conn.execute(
                    "SELECT adjusted_price, sell_price, buy_price FROM market_prices "
                    "WHERE type_id = ? AND region_id = ? ORDER BY fetch_time DESC LIMIT 1",
                    (mid, mat_region_id),
                ).fetchone()
                if not row:
                    row = conn.execute(
                        "SELECT adjusted_price, sell_price, buy_price FROM market_prices "
                        "WHERE type_id = ? ORDER BY (adjusted_price > 0) DESC, fetch_time DESC LIMIT 1",
                        (mid,),
                    ).fetchone()
                if row:
                    adj = float(row[0] or 0)
                    sell = float(row[1] or 0)
                    buy = float(row[2] or 0)
                    # 材料/数据核心/解密器采购价优先取所选枢纽市价，EIV 优先取 adjusted_price
                    mkt_p = (buy or sell) if price_type_mat == "buy" else (sell or buy)
                    prices[mid] = mkt_p or adj
                    eiv_prices[mid] = adj or sell or buy

    eiv_manu = calc_eiv([(qty, eiv_prices.get(mid, 0.0)) for mid, qty in manu_materials])

    sci = 0.0
    try:
        sci = float(MarketRepository(db).get_system_cost_index(system_id, activity, hub=sell_hub) or 0.0)
    except Exception:
        log.debug("取 SCI 失败 activity=%s system=%s", activity, system_id, exc_info=True)

    structure_mult = max(0.0, float(structure_cost_mult or 1.0))
    facility_tax = float(fac_tax) / 100.0
    from domain.formulas import ALPHA_TAX

    alpha_tax = ALPHA_TAX if bool((char_config or {}).get("is_alpha", False)) else 0.0

    if activity == ACTIVITY_INVENTION:
        base_runs = max(1, max_production_limit)
        total_attempts = max(1, runs) * max(1, parallels)
        cost = invention_plan_cost(
            base_probability=base_probability,
            materials=bp_materials,
            prices=prices,
            sci=sci,
            science_skill_1=s1,
            science_skill_2=s2,
            encryption_skill=enc,
            decryptor=decryptor,
            base_runs=base_runs,
            attempts_override=total_attempts,
            input_bpc_cost_per_run=float(plan_data.get("input_bpc_cost_per_run") or 0.0),
            success_rate_override=plan_data.get("success_rate"),
            actual_output_runs=plan_data.get("actual_output_runs"),
            job_value=0.02 * eiv_manu * total_attempts,
            structure_mult=structure_mult,
            facility_tax=facility_tax,
            alpha_tax=alpha_tax,
        )
        job_k = max(1, runs)
        fee_denom = max(1, total_attempts)
        output_runs = int(cost["output_runs"])
        extra = {
            "success_rate": cost["success_rate"],
            "attempts": cost["attempts"],
            "runs_per_bpc": cost["runs_per_bpc"],
            "bpc_unit_cost": cost["bpc_unit_cost"],
            "output_runs": output_runs,
            "expected_runs": cost["expected_runs"],
            "max_output_runs": cost["max_output_runs"],
            "is_actual": cost["is_actual"],
            "base_probability": round(base_probability, 4),
            "skills": skill_note,
            "decryptor": decryptor.name if decryptor else "",
            "base_runs": base_runs,
            "science_skill_1": s1,
            "science_skill_2": s2,
            "encryption_skill": enc,
        }
    elif activity == ACTIVITY_COPYING:
        copies = max(1, parallels)
        total_runs = copy_job_runs(copies, runs, max_production_limit)
        cost = copying_plan_cost(
            materials=bp_materials,
            prices=prices,
            sci=sci,
            total_copy_runs=total_runs,
            copies=copies,
            job_value=0.02 * eiv_manu * total_runs,
            structure_mult=structure_mult,
            facility_tax=facility_tax,
            alpha_tax=alpha_tax,
        )
        job_k = total_runs
        fee_denom = max(1, job_k)
        output_runs = total_runs
        extra = {
            "copies": copies,
            "runs_per_copy": cost["runs_per_copy"],
            "per_copy_cost": cost["per_copy_cost"],
            "max_production_limit": max_production_limit,
        }
    else:
        if activity == ACTIVITY_RESEARCH_TE:
            target_level = max(1, te_percent_to_level(runs))
            current_level = te_percent_to_level(plan_data.get("te_level") or 0)
        else:
            target_level = max(1, runs)
            current_level = int(plan_data.get("me_level") or 0)
        current_level = max(0, current_level)
        levels_to_do = max(0, target_level - current_level)
        base_delta = research_level_base_delta(target_level=target_level, current_level=current_level)
        if levels_to_do > 0:
            cost = research_plan_cost(
                materials=bp_materials,
                prices=prices,
                sci=sci,
                target_level=levels_to_do,
                job_value=RESEARCH_PROCESS_TIME_VALUE_RATE * base_delta * eiv_manu,
                structure_mult=structure_mult,
                facility_tax=facility_tax,
                alpha_tax=alpha_tax,
            )
        else:
            cost = {"material_cost": 0.0, "fee": 0.0, "total_cost": 0.0, "materials": []}
        job_k = levels_to_do
        fee_denom = max(1, job_k)
        output_runs = 1
        extra = {
            "target_level": target_level,
            "current_level": current_level,
            "time_is_approximate": False,
        }

    research_skill = int(skills.get(RESEARCH_TIME_SKILL, 0) or 0)
    metallurgy_skill = int(skills.get(METALLURGY_TIME_SKILL, 0) or 0)
    science_skill = int(skills.get(SCIENCE_TIME_SKILL, 0) or 0)
    adv_industry_skill = int(skills.get(ADV_INDUSTRY_TIME_SKILL, 0) or 0)
    if activity in (ACTIVITY_RESEARCH_ME, ACTIVITY_RESEARCH_TE):
        total_seconds = research_level_time_seconds(
            base_time, target_level=target_level, current_level=current_level
        ) * science_job_time(
            1.0,
            activity=activity,
            research_skill=research_skill,
            metallurgy_skill=metallurgy_skill,
            science_skill=science_skill,
            adv_industry_skill=adv_industry_skill,
            structure_time_mod=structure_time_mod,
        )
        time_per_job = total_seconds / job_k if job_k else 0.0
    else:
        time_per_job = science_job_time(
            base_time,
            activity=activity,
            research_skill=research_skill,
            metallurgy_skill=metallurgy_skill,
            science_skill=science_skill,
            adv_industry_skill=adv_industry_skill,
            structure_time_mod=structure_time_mod,
        )
        total_seconds = time_per_job * job_k

    material_cost = float(cost.get("material_cost", cost.get("total_material_cost", 0.0)))
    fee = float(cost.get("fee", cost.get("total_fee", 0.0)))
    input_bpc_cost = float(cost.get("input_bpc_cost", 0.0))
    total_cost = round(material_cost + fee + input_bpc_cost, 2)

    is_cost_only = activity != ACTIVITY_INVENTION
    downstream: dict = {}
    exp_runs_f = 0.0
    if activity == ACTIVITY_INVENTION:
        from domain.research import invention_output_me_te

        out_me, out_te = invention_output_me_te(decryptor)
        exp_runs_f = (
            float(plan_data["actual_output_runs"])
            if plan_data.get("actual_output_runs") is not None
            else float(cost.get("expected_runs") or 0.0)
        )
        unit_research_cost = round(total_cost / exp_runs_f, 2) if exp_runs_f > 0 else 0.0
        extra["bpc_unit_cost"] = unit_research_cost
        downstream = _estimate_downstream_t2_metrics(
            db,
            blueprint_type_id,
            output_me=out_me,
            output_te=out_te,
            mat_hub=mat_hub,
            sell_hub=sell_hub,
            price_type_mat=price_type_mat,
            price_type_prod=price_type_prod,
            system_id=system_id,
            char_config=char_config,
            bpc_unit_cost=unit_research_cost,
            expected_runs=exp_runs_f,
            fac_tax=fac_tax,
            mfg_calc_fn=mfg_calc_fn,
            mat_hangar_id=plan_data.get("mat_hangar_id"),
        )
        if downstream.get("downstream_available"):
            revenue = round(float(downstream["downstream_revenue_per_run"]) * max(0.0, exp_runs_f), 2)
            profit = float(downstream["expected_total_profit"])
            margin = float(downstream["expected_margin_pct"])
            iskph = round(profit / (total_seconds / 3600), 2) if total_seconds > 0 else 0.0
        else:
            revenue = 0.0
            profit = 0.0
            margin = 0.0
            iskph = 0.0
    elif activity == ACTIVITY_COPYING:
        unit_research_cost = round(total_cost / max(1, output_runs), 2)
        revenue = 0.0
        profit = 0.0
        margin = 0.0
        iskph = 0.0
    else:
        unit_research_cost = round(total_cost / max(1, job_k), 2)
        revenue = 0.0
        profit = 0.0
        margin = 0.0
        iskph = 0.0

    hours_per_job = (time_per_job / 3600) if time_per_job else 0.0

    return {
        "material_cost": round(material_cost, 2),
        "total_cost": total_cost,
        "unit_research_cost": unit_research_cost,
        "is_cost_only": is_cost_only,
        "profit": round(profit, 2),
        "margin": round(margin, 2),
        "score": 0.0,
        "iskph": iskph,
        "calculated_time": round(total_seconds),
        "daily_output": round((24.0 / hours_per_job) if hours_per_job > 0 else 0.0, 1),
        "revenue": revenue,
        "fees": round(fee, 2),
        "materials": materials_with_names(db, cost.get("materials", []), prices),
        "revenue_per_run": round(
            revenue / (exp_runs_f if (activity == ACTIVITY_INVENTION and exp_runs_f > 0) else max(1, job_k)), 2
        ),
        "fees_per_run": round(fee / fee_denom, 2),
        "structure_mat_saving": 1.0,
        "structure_time_mod": round(structure_time_mod, 4),
        "structure_cost_mult": round(structure_mult, 4),
        "facility_tax_pct": round(fac_tax, 3),
        "solar_system_id": effective_system_id,
        "status": "",
        "activity": activity,
        "input_blueprint_type_id": input_bp_type_id,
        "breakdown": {
            "activity": activity,
            "is_cost_only": is_cost_only,
            "material_cost": round(material_cost, 2),
            "installation_fee": round(fee, 2),
            "input_bpc_cost": round(input_bpc_cost, 2),
            "total_cost": total_cost,
            "unit_research_cost": unit_research_cost,
            "sci": round(sci, 6),
            "structure_cost_mult": round(structure_mult, 4),
            "structure_time_mod": round(structure_time_mod, 4),
            "facility_tax_pct": round(fac_tax, 3),
            "job_count": job_k,
            "time_per_job": round(time_per_job),
            "total_time": round(total_seconds),
            **extra,
            **downstream,
        },
    }
