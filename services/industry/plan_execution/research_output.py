"""科研产出处理：BPC 入库与期望成本、蓝图原本等级提升、单流程产出量。"""

from __future__ import annotations

from core.logger import log
from services.industry.plan_bp_binding import get_plan_blueprints
from services.industry.plan_execution.runtime import _container
from services.storage.blueprint_reader import get_blueprint_products


def _expected_bpc_cost_per_run(product_type_id: int) -> float:
    """T2 发明产出的**期望单流程成本**（ISK/流程）；算不出 → 0（不写库）。

    复用 `services.industry.research_plans.research_cost_per_run`（与机库「自动填写每流程成本」
    同一口径）：取**命中该产物蓝图**的 outcome，而不是「最便宜的产物」。
    """
    from services.industry.research_plans import research_cost_per_run

    try:
        info = research_cost_per_run(_container().db, int(product_type_id))
    except Exception:
        log.exception("计算发明 BPC 单流程成本失败 bp=%s", product_type_id)
        return 0.0
    if not info or info.get("kind") != "invention":
        return 0.0
    outcomes = info.get("outcomes") or []
    matched = next((o for o in outcomes if int(o.get("blueprint_type_id") or 0) == int(product_type_id)), None)
    value = float((matched or {}).get("cost_per_run") or 0.0)
    if value <= 0:
        value = float(info.get("cost_per_run") or 0.0)
    return max(0.0, value)


def _deposit_research_output(
    conn,
    *,
    plan_id: int,
    activity: str,
    product_type_id: int | None,
    deposit_hangar_id: int | None,
    runs: int,
    parallels: int,
    actual_output_runs: int | None,
    actual_bpc_count: int | None = None,
    decryptor_type_id: int | None,
    messages: list[str],
) -> int:
    """把科研作业的产出（BPC）写入 user_blueprints。返回 1=有入库，0=跳过。

    - 拷贝：产出 parallels 份 BPC，每份 runs 流程；ME/TE 继承输入原图（游戏口径）。
    - 发明：产出 **成功产线数** 份 T2 BPC，每份流程数 = `actual_output_runs ÷ 张数`
      （NULL=未回填不写；0=失败不产出），ME/TE 由解码器决定（见 domain.research）。

    同机库 + 同蓝图 + 同 ME/TE + 同 runs 的已有 BPC → 累加 quantity，不新增行。
    发明产出的 T2 BPC 同时记录期望单流程成本（`cost_per_run`，制造评分按它计入利润）。
    """
    from domain.research import get_decryptor, invention_output_me_te
    from services.industry import plan_execution
    from services.infra.ui_text import text as t
    from services.storage import inventory_manager

    if not product_type_id:
        messages.append(
            t("计划无产物 type_id，跳过产出蓝图入库", "Plan has no product type_id; skipping blueprint output deposit")
        )
        return 0
    if not deposit_hangar_id or deposit_hangar_id <= 0:
        messages.append(
            t("未设置产出机库，跳过产出蓝图入库", "No output hangar set; skipping blueprint output deposit")
        )
        return 0

    if activity == "invention":
        if actual_output_runs is None:
            messages.append(
                t("发明未回填实际产出，跳过入库", "Invention actual output not filled in; skipping deposit")
            )
            return 0
        if actual_output_runs <= 0:
            messages.append(t("发明失败，无产出蓝图入库", "Invention failed; no blueprint output to deposit"))
            return 0
        out_qty = max(1, int(actual_bpc_count or 1))
        total_out_runs = int(actual_output_runs)
        if total_out_runs < out_qty:
            out_qty = total_out_runs
            out_runs = 1
        else:
            out_runs = max(1, total_out_runs // out_qty)
        me, te = invention_output_me_te(get_decryptor(decryptor_type_id))
    else:
        out_runs = max(1, int(runs))
        me, te = _input_blueprint_me_te(conn, plan_id)
        out_qty = max(1, int(parallels))

    cost_per_run = plan_execution._expected_bpc_cost_per_run(int(product_type_id)) if activity == "invention" else 0.0

    existing = conn.execute(
        "SELECT id, quantity, COALESCE(cost_per_run, 0) FROM user_blueprints "
        "WHERE hangar_id=? AND blueprint_type_id=? AND is_bpo=0 AND me_level=? AND te_level=? "
        "AND runs=? AND COALESCE(notes,'')='' LIMIT 1",
        (deposit_hangar_id, product_type_id, me, te, out_runs),
    ).fetchone()
    specs = t(
        f"{out_qty} 份 × {out_runs} 流程，ME{me}/TE{te}",
        f"{out_qty} copies × {out_runs} runs, ME{me}/TE{te}",
    )
    if existing:
        old_id = int(existing[0])
        old_qty = int(existing[1] or 0)
        old_cost = float(existing[2] or 0.0)
        conn.execute("UPDATE user_blueprints SET quantity = quantity + ? WHERE id=?", (out_qty, old_id))
        if cost_per_run > 0:
            merged_cost = (
                (old_qty * old_cost + out_qty * cost_per_run) / (old_qty + out_qty)
                if old_cost > 0 and old_qty + out_qty > 0
                else cost_per_run
            )
            conn.execute("UPDATE user_blueprints SET cost_per_run = ? WHERE id=?", (merged_cost, old_id))
        messages.append(
            t(
                f"产出蓝图已并入库存同规格 BPC（{specs}）",
                f"Output blueprint merged into an existing matching BPC in stock ({specs})",
            )
        )
    else:
        inventory_manager.add_blueprint(
            deposit_hangar_id,
            product_type_id,
            is_bpo=False,
            me_level=me,
            te_level=te,
            runs=out_runs,
            quantity=out_qty,
            cost_per_run=cost_per_run,
            conn=conn,
        )
        messages.append(t(f"产出蓝图已入库（{specs}）", f"Output blueprint deposited into stock ({specs})"))
    return 1


def _improve_bound_bpo_level(
    conn,
    *,
    plan_id: int,
    activity: str,
    target_level: int,
    messages: list[str],
) -> int:
    """ME/TE 研究完成：把绑定**蓝图原本**的等级提到目标等级（只升不降）。返回 1=改了。

    游戏规则（`docs/eve_wiki_knowledge_base.md`「材料效率研究」「时间效率研究」）：
    研究只能作用于蓝图原本（BPO）—— 基于蓝图拷贝不能再研究；作用对象是原本本身，
    上限 ME 10 / TE 20（`create_research_plan` 侧已夹紧）。
    """
    from services.industry.plan_job_kinds import ACTIVITY_RESEARCH_ME, ACTIVITY_RESEARCH_TE
    from services.infra.ui_text import text as t

    sql = {
        ACTIVITY_RESEARCH_ME: (
            "ME",
            "SELECT is_bpo, me_level FROM user_blueprints WHERE id=?",
            "UPDATE user_blueprints SET me_level=? WHERE id=?",
        ),
        ACTIVITY_RESEARCH_TE: (
            "TE",
            "SELECT is_bpo, te_level FROM user_blueprints WHERE id=?",
            "UPDATE user_blueprints SET te_level=? WHERE id=?",
        ),
    }.get(activity)
    if sql is None:
        return 0
    label, select_sql, update_sql = sql

    bound = get_plan_blueprints(plan_id, conn=conn)
    if not bound:
        messages.append(
            t(
                "研究计划未绑定蓝图原本，跳过等级提升",
                "Research plan has no bound blueprint original; skipping level upgrade",
            )
        )
        return 0
    target = max(0, int(target_level or 0))
    if target <= 0:
        messages.append(
            t(
                "研究计划没记目标等级，跳过等级提升（可在编辑计划里补上）",
                "Research plan has no target level; skipping level upgrade (add it in Edit plan)",
            )
        )
        return 0

    changed = 0
    clean_bound = [int(b) for b in bound if int(b) > 0]
    row_map: dict[int, tuple[bool, int]] = {}
    if clean_bound:
        ph = ",".join("?" for _ in clean_bound)
        select_batch_sql = (
            select_sql.replace("WHERE id = ?", f"WHERE id IN ({ph})")
            .replace("WHERE id=?", f"WHERE id IN ({ph})")
            .replace("SELECT ", "SELECT id, ", 1)
        )
        for r in conn.execute(select_batch_sql, clean_bound).fetchall():
            row_map[int(r[0])] = (bool(r[1]), int(r[2] or 0))
    to_update: list[tuple[int, int]] = []
    for blueprint_id in bound:
        row = row_map.get(int(blueprint_id))
        if row is None or not row[0]:
            messages.append(
                t(
                    "绑定的不是蓝图原本，等级不生效（游戏规则：拷贝不能再研究）",
                    "The bound blueprint is not an original, so the level does not apply (game rule: copies cannot be researched)",
                )
            )
            continue
        current = row[1]
        if current >= target:
            messages.append(
                t(
                    f"蓝图原本 {label} 已是 {current} 级，无需提升（目标 {target}）",
                    f"Blueprint original {label} is already level {current}; no upgrade needed (target {target})",
                )
            )
            continue
        to_update.append((target, blueprint_id))
        messages.append(t(f"蓝图原本 {label} {current} → {target}", f"Blueprint original {label} {current} → {target}"))
        changed = 1
    if to_update:
        conn.executemany(update_sql, to_update)
    return changed


def _input_blueprint_me_te(conn, plan_id: int) -> tuple[int, int]:
    """取计划绑定输入蓝图的 ME/TE（拷贝产出的 BPC 继承原图等级）。缺失 → (0, 0)。"""
    row = conn.execute(
        "SELECT ub.me_level, ub.te_level FROM user_blueprints ub "
        "JOIN plan_blueprint_bindings b ON b.blueprint_id = ub.id "
        "WHERE b.plan_id = ? ORDER BY b.blueprint_id LIMIT 1",
        (plan_id,),
    ).fetchone()
    if row is None:
        return (0, 0)
    return (int(row[0] or 0), int(row[1] or 0))


def output_per_run(product_type_id: int, activity: str = "manufacturing") -> int:
    """蓝图单流程产出量（按产物与活动取配方，缺省 1）。

    走统一入口 `get_blueprint_products`：同一产物挂测试蓝图与真实蓝图时取真实蓝图
    （碳化钨 16672 的测试蓝图是 20/轮，真实配方是 10000/轮）。连接必须带 `ref`，
    否则没有 `item` 表可用来排除测试蓝图。
    """
    from services.industry.plan_job_kinds import normalize as normalize_activity

    act = normalize_activity(activity)
    try:
        with _container().db.connect("ref", "bp") as bp_conn:
            row = get_blueprint_products(bp_conn, product_type_id, act)
            return int(row[1]) if row and row[1] else 1
    except Exception:
        log.exception("查询产出量失败 type_id=%s activity=%s", product_type_id, act)
        return 1
