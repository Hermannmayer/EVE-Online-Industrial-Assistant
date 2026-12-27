"""科研/发明/拷贝成本预览与蓝图建议路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.container import get_container
from core.logger import log
from services.industry import (
    research_plans,
)
from services.industry.hangar_industry_config import resolve_hangar_industry_config
from services.infra import name_resolver, user_settings

from .._i18n_text import is_english
from .._i18n_text import text as t
from .schemas import _RESEARCH_ACTIVITY_MAP

router = APIRouter()


def _max_production_limit_column(conn: Any) -> str:
    """blueprint_activities 的 max_production_limit 取值表达式；旧蓝图缓存库缺该列时回退为 0。"""
    columns = {str(r[1]) for r in conn.execute("PRAGMA table_info(blueprint_activities)")}
    return "max_production_limit" if "max_production_limit" in columns else "0"


@router.get("/research/preview")
def preview_research_plan(
    type_id: int = Query(..., gt=0),
    activity: str = Query(default="invention"),
    char_name: str = Query(default=""),
    mat_hangar_id: int | None = Query(default=None),
    runs: int = Query(default=10, ge=1, le=10000),
    parallels: int = Query(default=1, ge=1, le=100),
    current_level: int = Query(default=0, ge=0, le=19),
    target_level: int = Query(default=10, ge=1, le=20),
    target_bp_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """智能解析 T1/T2 成品或蓝图，返回真实成功率、预期时长、库存蓝图现状及 9 种解码器对比。"""
    from domain.research import (
        ACTIVITY_COPYING,
        ACTIVITY_INVENTION,
        ACTIVITY_RESEARCH_ME,
        ACTIVITY_RESEARCH_TE,
        ADV_INDUSTRY_TIME_SKILL,
        DECRYPTORS,
        MAX_ME_LEVEL,
        MAX_TE_LEVEL,
        METALLURGY_TIME_SKILL,
        RESEARCH_TIME_SKILL,
        SCIENCE_TIME_SKILL,
    )
    from services.esi.char_config_resolver import resolve_char_config
    from services.industry.research_scoring import calculate_research_metrics, research_skill_levels

    norm_act = _RESEARCH_ACTIVITY_MAP.get(activity.strip().lower(), activity.strip().lower())
    if norm_act not in (ACTIVITY_INVENTION, ACTIVITY_COPYING, ACTIVITY_RESEARCH_ME, ACTIVITY_RESEARCH_TE):
        norm_act = ACTIVITY_INVENTION

    c = get_container()
    ps = user_settings.get_price_settings()
    mat_hub = str(ps.get("mat_hub") or "Jita")
    sell_hub = str(ps.get("prod_hub") or "Jita")
    price_type_mat = str(ps.get("mat_price_type") or "sell")
    price_type_prod = str(ps.get("prod_price_type") or "sell")

    char_cfg = resolve_char_config(char_name=char_name.strip()) if char_name.strip() else {}
    skills_map = (char_cfg or {}).get("skills", {}) or {}

    eff_hid = mat_hangar_id
    solar_system_id: int | None = None
    facility_name = ""
    structure_cost_mult = 1.0
    structure_time_mod = 1.0
    fac_tax = 0.25
    with c.db.connect("user") as uconn:
        if not eff_hid:
            settings_data = user_settings.load_settings()
            eff_hid = settings_data.get("default_research_hangar_id") or settings_data.get("default_mat_hangar_id")
        if eff_hid:
            hrow = uconn.execute(
                "SELECT solar_system_id, name FROM hangars WHERE id = ? LIMIT 1",
                (int(eff_hid),),
            ).fetchone()
            if hrow:
                solar_system_id = int(hrow[0]) if hrow[0] else None
                facility_name = str(hrow[1] or "")
    if not solar_system_id:
        solar_system_id = 30000142
    if eff_hid:
        hcfg = resolve_hangar_industry_config(int(eff_hid), activity=norm_act, system_id=solar_system_id)
        if hcfg.get("facility_tax") is not None:
            fac_tax = float(hcfg["facility_tax"])
        structure_time_mod = max(0.01, float(hcfg.get("structure_time_mod") or 1.0))
        structure_cost_mult = max(0.01, float(hcfg.get("structure_cost_mult") or 1.0))

    def _item_name(conn, tid: int) -> str:
        r = conn.execute("SELECT zh_name, en_name FROM item WHERE type_id = ? LIMIT 1", (int(tid),)).fetchone()
        return str((name_resolver.pick_item_name(r[0], r[1]) or tid) if r else tid)

    resolved_bp_id = int(type_id)
    with c.db.connect("bp", "ref") as conn:
        is_bp = (
            conn.execute(
                "SELECT 1 FROM blueprint_activities WHERE blueprint_type_id = ? LIMIT 1",
                (resolved_bp_id,),
            ).fetchone()
            is not None
        )
        if not is_bp:
            m_row = conn.execute(
                "SELECT blueprint_type_id FROM blueprint_products "
                "WHERE activity IN ('manufacturing', 'reaction') AND product_type_id = ? LIMIT 1",
                (resolved_bp_id,),
            ).fetchone()
            if m_row and m_row[0]:
                resolved_bp_id = int(m_row[0])

        t1_bp_id = 0
        t1_name = ""
        outcomes: list[dict[str, Any]] = []
        selected_t2_bp_id = 0
        max_prod_limit = 0
        if norm_act == ACTIVITY_INVENTION:
            src = research_plans.resolve_invention_source(conn, resolved_bp_id)
            if src is not None:
                t1_bp_id = int(src["t1_blueprint_type_id"])
                t1_name = str(src["t1_name"])
                outcomes = list(src["outcomes"])
                selected_t2_bp_id = int(target_bp_id) if target_bp_id else resolved_bp_id
                if not any(int(o["blueprint_type_id"]) == selected_t2_bp_id for o in outcomes):
                    selected_t2_bp_id = int(outcomes[0]["blueprint_type_id"]) if outcomes else resolved_bp_id
            else:
                out_rows = conn.execute(
                    "SELECT product_type_id, probability FROM blueprint_products "
                    "WHERE activity = 'invention' AND blueprint_type_id = ? ORDER BY product_type_id",
                    (resolved_bp_id,),
                ).fetchall()
                if out_rows:
                    t1_bp_id = resolved_bp_id
                    t1_name = _item_name(conn, t1_bp_id)
                    for o_bp, prob in out_rows:
                        outcomes.append(
                            {
                                "blueprint_type_id": int(o_bp),
                                "name": _item_name(conn, int(o_bp)),
                                "base_probability": float(prob or 0.0),
                            }
                        )
                    selected_t2_bp_id = int(target_bp_id) if target_bp_id else int(outcomes[0]["blueprint_type_id"])
                    if not any(int(o["blueprint_type_id"]) == selected_t2_bp_id for o in outcomes):
                        selected_t2_bp_id = int(outcomes[0]["blueprint_type_id"])
            inv_ids = [t1_bp_id, *(int(o["blueprint_type_id"]) for o in outcomes), selected_t2_bp_id]
            inv_names = name_resolver.resolve_item_display_names_batch(conn, inv_ids)
            if t1_bp_id:
                t1_name = inv_names.get(t1_bp_id, t1_name)
            for o in outcomes:
                o["name"] = inv_names.get(int(o["blueprint_type_id"]), str(o.get("name") or ""))
            if t1_bp_id:
                s1, s2, enc, skill_note = research_skill_levels(conn, t1_bp_id, "invention", skills_map)
            else:
                skill_note = ""
        else:
            lim_row = conn.execute(
                f"SELECT {_max_production_limit_column(conn)} FROM blueprint_activities "
                "WHERE blueprint_type_id = ? AND activity = 'copying' LIMIT 1",
                (resolved_bp_id,),
            ).fetchone()
            max_prod_limit = int(lim_row[0] or 0) if lim_row else 0
            skill_note = ""

        bp_display_name = _item_name(
            conn, selected_t2_bp_id if norm_act == ACTIVITY_INVENTION and selected_t2_bp_id else resolved_bp_id
        )

    owned_query_bp = t1_bp_id if norm_act == ACTIVITY_INVENTION and t1_bp_id else resolved_bp_id
    owned_bpos: list[dict[str, Any]] = []
    owned_bpcs: list[dict[str, Any]] = []
    try:
        with c.db.connect("user") as uconn:
            for bid, is_bpo, me_l, te_l, b_runs, b_qty, hid in uconn.execute(
                "SELECT id, is_bpo, me_level, te_level, runs, quantity, hangar_id "
                "FROM user_blueprints WHERE blueprint_type_id = ? ORDER BY is_bpo DESC, me_level DESC, runs DESC",
                (owned_query_bp,),
            ).fetchall():
                item = {
                    "id": int(bid),
                    "is_bpo": bool(is_bpo),
                    "me_level": int(me_l or 0),
                    "te_level": int(te_l or 0),
                    "runs": int(b_runs or 0),
                    "quantity": int(b_qty or 1),
                    "hangar_id": int(hid or 0) if hid else None,
                }
                if is_bpo:
                    owned_bpos.append(item)
                else:
                    owned_bpcs.append(item)
    except Exception:
        log.debug("查询库存蓝图现状失败 bp=%s", owned_query_bp, exc_info=True)

    time_skills = {
        "高级工业理论": int(skills_map.get(ADV_INDUSTRY_TIME_SKILL, 0) or 0),
        "科学原理": int(skills_map.get(SCIENCE_TIME_SKILL, 0) or 0),
        "研究概论": int(skills_map.get(RESEARCH_TIME_SKILL, 0) or 0),
        "冶金学": int(skills_map.get(METALLURGY_TIME_SKILL, 0) or 0),
    }

    if norm_act == ACTIVITY_INVENTION:
        if not t1_bp_id or not selected_t2_bp_id:
            return {
                "ok": False,
                "activity": norm_act,
                "message": t(
                    "该物品/蓝图没有对应的 T2 发明路径",
                    "This item/blueprint has no matching T2 invention path",
                ),
                "resolved_blueprint_type_id": resolved_bp_id,
                "outcomes": [],
                "decryptor_comparison": [],
            }
        eff_runs = max(1, int(runs))
        eff_parallels = max(1, int(parallels))
        dec_list: list[Any] = [None, *DECRYPTORS.values()]
        comparison: list[dict[str, Any]] = []
        downstream_name_updates: list[tuple[int, int]] = []
        for dec in dec_list:
            m = calculate_research_metrics(
                {
                    "product_type_id": selected_t2_bp_id,
                    "blueprint_type_id": selected_t2_bp_id,
                    "activity": ACTIVITY_INVENTION,
                    "decryptor_type_id": dec.type_id if dec else None,
                },
                char_cfg,
                activity=ACTIVITY_INVENTION,
                mat_hub=mat_hub,
                sell_hub=sell_hub,
                price_type_mat=price_type_mat,
                price_type_prod=price_type_prod,
                system_id=solar_system_id,
                effective_system_id=solar_system_id,
                structure_cost_mult=structure_cost_mult,
                structure_time_mod=structure_time_mod,
                fac_tax=fac_tax,
                runs=eff_runs,
                parallels=eff_parallels,
            )
            bd = m.get("breakdown") or {}
            comparison.append(
                {
                    "decryptor_type_id": dec.type_id if dec else None,
                    "decryptor_name": dec.name if dec else t("不使用解码器", "No decryptor"),
                    "prob_mult": float(dec.prob_mult) if dec else 1.0,
                    "runs_mod": int(dec.runs_mod) if dec else 0,
                    "me_mod": int(dec.me_mod) if dec else 0,
                    "te_mod": int(dec.te_mod) if dec else 0,
                    "success_rate": float(bd.get("success_rate") or 0.0),
                    "base_probability": float(bd.get("base_probability") or 0.0),
                    "runs_per_bpc": int(bd.get("runs_per_bpc") or 1),
                    "base_runs": int(bd.get("base_runs") or 1),
                    "output_me": int(bd.get("output_me") or 2),
                    "output_te": int(bd.get("output_te") or 4),
                    "attempts": int(bd.get("attempts") or (eff_runs * eff_parallels)),
                    "expected_runs": float(bd.get("expected_runs") or 0.0),
                    "expected_bpc": round(float(bd.get("attempts") or 0) * float(bd.get("success_rate") or 0.0), 2),
                    "material_cost": float(bd.get("material_cost") or 0.0),
                    "fee": float(bd.get("installation_fee") or 0.0),
                    "total_cost": float(bd.get("total_cost") or 0.0),
                    "bpc_unit_cost": float(bd.get("bpc_unit_cost") or 0.0),
                    "time_per_job": int(bd.get("time_per_job") or 0),
                    "total_time": int(bd.get("total_time") or 0),
                    "downstream_available": bool(bd.get("downstream_available", False)),
                    "downstream_product_name": str(bd.get("downstream_product_name") or ""),
                    "downstream_revenue_per_run": float(bd.get("downstream_revenue_per_run") or 0.0),
                    "downstream_mfg_cost_per_run": float(bd.get("downstream_mfg_cost_per_run") or 0.0),
                    "expected_net_profit_per_run": float(bd.get("expected_net_profit_per_run") or 0.0),
                    "expected_total_profit": float(bd.get("expected_total_profit") or 0.0),
                    "expected_margin_pct": float(bd.get("expected_margin_pct") or 0.0),
                    "sci": float(bd.get("sci") or 0.0),
                    "recommended": False,
                }
            )
            downstream_tid = int(bd.get("downstream_product_type_id") or 0)
            if downstream_tid > 0:
                downstream_name_updates.append((len(comparison) - 1, downstream_tid))
        if is_english() and downstream_name_updates:
            with c.db.connect("ref") as ref_conn:
                resolved_names = name_resolver.resolve_item_names_batch(
                    ref_conn, [tid for _idx, tid in downstream_name_updates]
                )
            for idx, tid in downstream_name_updates:
                if resolved_names.get(tid):
                    comparison[idx]["downstream_product_name"] = resolved_names[tid]
        avail_rows = [r for r in comparison if r["downstream_available"]]
        if avail_rows:
            best = max(avail_rows, key=lambda r: r["expected_margin_pct"])
            best["recommended"] = True
        else:
            best = min(comparison, key=lambda r: r["bpc_unit_cost"] if r["bpc_unit_cost"] > 0 else float("inf"))
            best["recommended"] = True

        total_t1_bpc_runs = sum(b["runs"] * b["quantity"] for b in owned_bpcs)
        return {
            "ok": True,
            "activity": norm_act,
            "t1_blueprint_type_id": t1_bp_id,
            "t1_blueprint_name": t1_name,
            "selected_blueprint_type_id": selected_t2_bp_id,
            "selected_blueprint_name": bp_display_name,
            "outcomes": outcomes,
            "solar_system_id": solar_system_id,
            "facility_name": facility_name,
            "mat_hangar_id": eff_hid,
            "skill_note": skill_note,
            "time_skills": time_skills,
            "owned_bpos": owned_bpos,
            "owned_bpcs": owned_bpcs,
            "owned_t1_bpc_runs": total_t1_bpc_runs,
            "sci": comparison[0]["sci"] if comparison else 0.0,
            "structure_time_mod": round(structure_time_mod, 4),
            "structure_cost_mult": round(structure_cost_mult, 4),
            "decryptor_comparison": comparison,
        }

    # copying / ME / TE
    eff_cur = int(current_level)
    eff_tgt = int(target_level)
    max_lvl = (
        MAX_ME_LEVEL if norm_act == ACTIVITY_RESEARCH_ME else MAX_TE_LEVEL if norm_act == ACTIVITY_RESEARCH_TE else 0
    )
    if norm_act in (ACTIVITY_RESEARCH_ME, ACTIVITY_RESEARCH_TE):
        eff_tgt = min(max_lvl, max(1, eff_tgt))
        eff_cur = min(max(0, eff_cur), max(0, eff_tgt - 1))
        m_runs = eff_tgt
        m_parallels = 1
    else:
        m_runs = min(max(1, max_prod_limit or 10000), max(1, int(runs)))
        m_parallels = max(1, int(parallels))

    m = calculate_research_metrics(
        {
            "product_type_id": resolved_bp_id,
            "blueprint_type_id": resolved_bp_id,
            "activity": norm_act,
            "me_level": eff_cur if norm_act == ACTIVITY_RESEARCH_ME else 0,
            "te_level": eff_cur if norm_act == ACTIVITY_RESEARCH_TE else 0,
        },
        char_cfg,
        activity=norm_act,
        mat_hub=mat_hub,
        sell_hub=sell_hub,
        price_type_mat=price_type_mat,
        price_type_prod=price_type_prod,
        system_id=solar_system_id,
        effective_system_id=solar_system_id,
        structure_cost_mult=structure_cost_mult,
        structure_time_mod=structure_time_mod,
        fac_tax=fac_tax,
        runs=m_runs,
        parallels=m_parallels,
    )
    bd = m.get("breakdown") or {}
    return {
        "ok": True,
        "activity": norm_act,
        "selected_blueprint_type_id": resolved_bp_id,
        "selected_blueprint_name": bp_display_name,
        "solar_system_id": solar_system_id,
        "facility_name": facility_name,
        "mat_hangar_id": eff_hid,
        "max_production_limit": max_prod_limit or int(bd.get("max_production_limit") or 0),
        "max_level": max_lvl,
        "current_level": eff_cur,
        "target_level": eff_tgt,
        "copies": int(bd.get("copies") or m_parallels),
        "runs_per_copy": int(bd.get("runs_per_copy") or m_runs),
        "total_copy_runs": int(bd.get("copies") or m_parallels) * int(bd.get("runs_per_copy") or m_runs),
        "material_cost": float(bd.get("material_cost") or 0.0),
        "fee": float(bd.get("installation_fee") or 0.0),
        "total_cost": float(bd.get("total_cost") or 0.0),
        "unit_research_cost": float(bd.get("unit_research_cost") or 0.0),
        "per_copy_cost": float(bd.get("per_copy_cost") or 0.0),
        "time_per_job": int(bd.get("time_per_job") or 0),
        "total_time": int(bd.get("total_time") or 0),
        "sci": float(bd.get("sci") or 0.0),
        "structure_time_mod": round(structure_time_mod, 4),
        "structure_cost_mult": round(structure_cost_mult, 4),
        "time_skills": time_skills,
        "owned_bpos": owned_bpos,
        "owned_bpcs": owned_bpcs,
    }


@router.get("/blueprints/{bp_id}/research-cost")
def get_blueprint_research_cost(
    bp_id: int,
    solar_system_id: int | None = Query(default=None),
    char_name: str = Query(default=""),
    current_level: int = Query(default=0, ge=0, le=19),
    target_level: int = Query(default=10, ge=1, le=20),
) -> dict[str, Any]:
    """估算蓝图的发明/拷贝/ME/TE 系统费用与耗时（复用 `services/research_plans.py`）。"""
    from domain.research import (
        ACTIVITY_RESEARCH_ME,
        ACTIVITY_RESEARCH_TE,
        ADV_INDUSTRY_TIME_SKILL,
        METALLURGY_TIME_SKILL,
        RESEARCH_TIME_SKILL,
        research_level_time_seconds,
        science_job_time,
        te_percent_to_level,
    )
    from services.esi.char_config_resolver import resolve_char_config

    c = get_container()
    char_cfg = resolve_char_config(char_name=char_name.strip()) if char_name.strip() else {}
    skills_map = (char_cfg or {}).get("skills", {}) or {}
    adv_industry_skill = int(skills_map.get(ADV_INDUSTRY_TIME_SKILL, 0) or 0)
    research_skill = int(skills_map.get(RESEARCH_TIME_SKILL, 0) or 0)
    metallurgy_skill = int(skills_map.get(METALLURGY_TIME_SKILL, 0) or 0)
    settings_data = user_settings.load_settings()
    hangar_id = settings_data.get("default_research_hangar_id") or settings_data.get("default_mat_hangar_id")
    cost = research_plans.research_cost_per_run(
        c.db,
        bp_id,
        solar_system_id=solar_system_id,
        char_config=char_cfg,
    )

    activities: dict[str, dict[str, Any]] = {}
    with c.db.connect("bp") as conn:
        limit_expr = _max_production_limit_column(conn)
        for act, base_time, max_limit in conn.execute(
            f"SELECT activity, time, {limit_expr} FROM blueprint_activities WHERE blueprint_type_id = ?",
            (bp_id,),
        ).fetchall():
            act_s = str(act or "")
            act_norm = _RESEARCH_ACTIVITY_MAP.get(act_s, act_s)
            base_sec = int(base_time or 0)
            entry: dict[str, Any] = {
                "base_time_sec": base_sec,
                "max_production_limit": int(max_limit or 0),
            }
            if act_norm in (ACTIVITY_RESEARCH_ME, ACTIVITY_RESEARCH_TE):
                if act_norm == ACTIVITY_RESEARCH_TE:
                    tgt = max(1, te_percent_to_level(target_level))
                    cur = min(max(0, te_percent_to_level(current_level)), tgt - 1)
                else:
                    tgt = min(10, max(1, target_level))
                    cur = min(max(0, current_level), tgt - 1)
                hangar_cfg = (
                    resolve_hangar_industry_config(int(hangar_id), activity=act_norm, system_id=solar_system_id)
                    if hangar_id
                    else None
                )
                structure_time_mod = float(hangar_cfg["structure_time_mod"]) if hangar_cfg else 1.0
                entry["estimated_time_sec"] = round(
                    research_level_time_seconds(base_sec, target_level=tgt, current_level=cur)
                    * science_job_time(
                        1.0,
                        activity=act_norm,
                        research_skill=research_skill,
                        metallurgy_skill=metallurgy_skill,
                        adv_industry_skill=adv_industry_skill,
                        structure_time_mod=structure_time_mod,
                    ),
                    1,
                )
                entry["from_level"] = cur
                entry["to_level"] = tgt
            else:
                entry["estimated_time_sec"] = float(base_sec)
            activities[act_s] = entry

    if cost is None and not activities:
        raise HTTPException(
            status_code=404,
            detail=t(
                f"未找到蓝图 #{bp_id} 的研究/拷贝数据",
                f"No research/copy data found for blueprint #{bp_id}",
            ),
        )

    return {
        "blueprint_type_id": bp_id,
        "solar_system_id": solar_system_id,
        "kind": cost.get("kind") if cost else None,
        "cost_per_run": cost.get("cost_per_run") if cost else 0.0,
        "research": cost,
        "activities": activities,
    }


@router.get("/blueprints/suggest")
def suggest_blueprints(
    q: str = Query(default=""),
    limit: int = Query(default=15, ge=1, le=50),
) -> list[dict[str, Any]]:
    """联想可制造/反应蓝图对应的产品与蓝图名称，仅返回 `blueprint.db` 中有产出的条目。"""
    keyword = (q or "").strip()
    if not keyword:
        return []
    like = f"%{keyword}%"
    c = get_container()
    en_order = name_resolver.current_item_language() == "en-US"
    prod_col = "COALESCE(NULLIF(i.en_name, ''), i.zh_name)" if en_order else "i.zh_name"
    bp_col = "COALESCE(NULLIF(bi.en_name, ''), bi.zh_name)" if en_order else "bi.zh_name"
    with c.db.connect("bp", "ref") as conn:
        rows = conn.execute(
            f"""
            SELECT DISTINCT
                p.product_type_id AS type_id,
                COALESCE(i.zh_name, i.en_name, '') AS zh_name,
                COALESCE(i.en_name, '') AS en_name,
                p.blueprint_type_id AS blueprint_type_id,
                COALESCE(bi.zh_name, bi.en_name, '') AS bp_zh_name,
                COALESCE(bi.en_name, '') AS bp_en_name
            FROM blueprint_products p
            LEFT JOIN ref.item i ON i.type_id = p.product_type_id
            LEFT JOIN ref.item bi ON bi.type_id = p.blueprint_type_id
            WHERE p.activity IN ('manufacturing', 'reaction')
              AND (
                i.zh_name LIKE ?
                OR i.en_name LIKE ?
                OR bi.zh_name LIKE ?
                OR bi.en_name LIKE ?
                OR CAST(p.product_type_id AS TEXT) = ?
                OR CAST(p.blueprint_type_id AS TEXT) = ?
              )
            ORDER BY
                CASE
                    WHEN {prod_col} = ? OR {bp_col} = ? THEN 0
                    WHEN {prod_col} LIKE ? OR {bp_col} LIKE ? THEN 1
                    ELSE 2
                END,
                LENGTH({prod_col}) ASC
            LIMIT ?
            """,
            (like, like, like, like, keyword, keyword, keyword, keyword, f"{keyword}%", f"{keyword}%", int(limit)),
        ).fetchall()
    result: list[dict[str, Any]] = []
    for r in rows:
        row = {
            "type_id": int(r[0]),
            "zh_name": str(r[1] or ""),
            "en_name": str(r[2] or ""),
            "blueprint_type_id": int(r[3]),
            "bp_zh_name": str(r[4] or ""),
            "bp_en_name": str(r[5] or ""),
        }
        name_resolver.localize_item_row(row)
        row["bp_zh_name"] = name_resolver.pick_item_name(r[4], r[5])
        result.append(row)
    return result
