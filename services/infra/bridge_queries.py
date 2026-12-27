"""QML Bridge 专用只读与轻量查询收敛层，负责执行各 Bridge 下沉的 SQL 查询。"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from services.industry.plan_job_kinds import material_activity
from services.industry.plan_metrics import copying_plan_cost, invention_plan_cost
from services.industry.research_plans import (
    invention_base_runs,
    max_production_limit_column,
    resolve_invention_source,
)
from services.market.scoring_service import get_system_cost_index
from services.storage.blueprint_reader import get_blueprint_products

__all__ = [
    "build_research_cost_rows",
    "get_child_and_active_mother_plans",
    "get_copying_max_limit",
    "get_invention_source_bundle",
    "get_items_by_market_group",
    "get_research_dialog_context",
    "read_market_snapshots",
]


def _positive_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if num > 0 else None


def read_market_snapshots(
    db: Any,
    type_ids: Iterable[int],
    region_id: int,
    days: int = 60,
    today: date | None = None,
    chunk_size: int = 400,
) -> dict[int, list[tuple[str, float]]]:
    """查询 `market_volume_snapshots` 中的挂单价序列 `{type_id: [(date, price)]}`（升序，仅保留 > 0）。"""
    ids = sorted({int(t) for t in type_ids if t})
    out: dict[int, list[tuple[str, float]]] = {}
    if not ids:
        return out
    ref_day = today or date.today()
    end = ref_day.isoformat()
    start = (ref_day - timedelta(days=max(1, int(days)) - 1)).isoformat()
    with db.connect("mkt") as conn:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_volume_snapshots'"
        ).fetchone():
            return out
        for offset in range(0, len(ids), chunk_size):
            chunk = ids[offset : offset + chunk_size]
            placeholders = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"SELECT type_id, date, sell_price FROM market_volume_snapshots "
                f"WHERE region_id = ? AND type_id IN ({placeholders}) "
                f"AND date >= ? AND date <= ? ORDER BY type_id, date",
                (int(region_id), *chunk, start, end),
            ).fetchall()
            for type_id, day, price in rows:
                value = _positive_float(price)
                if value is None:
                    continue
                out.setdefault(int(type_id), []).append((str(day)[:10], value))
    return out


def get_items_by_market_group(db: Any) -> dict[int, set[int]]:
    """查询 ref 库中 `market_group_id -> {type_id}` 的映射。"""
    items_by_group: dict[int, set[int]] = {}
    with db.connect("ref") as conn:
        for gid, tid in conn.execute("SELECT market_group_id, type_id FROM item WHERE market_group_id IS NOT NULL"):
            items_by_group.setdefault(int(gid), set()).add(int(tid))
    return items_by_group


def get_child_and_active_mother_plans(db: Any) -> tuple[list[dict[str, Any]], set[int]]:
    """查询所有子级生产计划与全库活跃母项 ID 集合 `(child_rows, active_mother_ids)`。"""
    with db.connect("user") as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT id, product_type_id, group_number, sub_level, component_parent_type_id, "
                "source_mother_ids, status FROM production_plans WHERE sub_level > 0"
            ).fetchall()
        ]
        active_mothers = {
            int(r[0])
            for r in conn.execute(
                "SELECT id FROM production_plans WHERE sub_level = 0 AND status NOT IN ('completed','done')"
            ).fetchall()
        }
    return rows, active_mothers


def get_copying_max_limit(db: Any, blueprint_type_id: int) -> int | None:
    """查询蓝图拷贝活动的最大授权流程；无拷贝活动时返回 None。"""
    with db.connect("bp") as conn:
        row = conn.execute(
            f"SELECT {max_production_limit_column(conn)} FROM blueprint_activities "
            "WHERE blueprint_type_id = ? AND activity = 'copying' LIMIT 1",
            (int(blueprint_type_id),),
        ).fetchone()
    if not row:
        return None
    return int(row[0] or 1)


def get_invention_source_bundle(db: Any, blueprint_type_id: int) -> tuple[dict[str, Any] | None, dict[int, int]]:
    """查询蓝图发明来源及各产物基础流程 `{outcome_bp_id: base_runs}`。"""
    with db.connect("bp", "ref") as conn:
        src = resolve_invention_source(conn, int(blueprint_type_id))
        if src is None:
            return None, {}
        t1_id = int(src["t1_blueprint_type_id"])
        base_runs = {
            int(oc["blueprint_type_id"]): invention_base_runs(conn, int(oc["blueprint_type_id"]), t1_id)
            for oc in src["outcomes"]
        }
    return src, base_runs


def get_research_dialog_context(
    db: Any, type_id: int, kind: str
) -> tuple[int, dict[str, Any] | None, int | None, dict[int, int]] | None:
    """解析物品或蓝图对应的研究弹窗上下文 `(bp_id, src, copy_limit, base_runs)`；无蓝图时返回 None。"""
    bp_id = int(type_id)
    with db.connect("bp", "ref") as conn:
        is_bp_item = bool(
            conn.execute("SELECT 1 FROM blueprint_activities WHERE blueprint_type_id = ? LIMIT 1", (bp_id,)).fetchone()
        )
        if not is_bp_item:
            row = get_blueprint_products(conn, bp_id, "manufacturing")
            if not row:
                return None
            bp_id = int(row[0])
        src = resolve_invention_source(conn, bp_id) if kind == "invention" else None
        copy_row = conn.execute(
            f"SELECT {max_production_limit_column(conn)} FROM blueprint_activities "
            "WHERE blueprint_type_id = ? AND activity = 'copying' LIMIT 1",
            (bp_id,),
        ).fetchone()
        copy_limit = int(copy_row[0] or 1) if copy_row else None
        base_runs = (
            {
                int(oc["blueprint_type_id"]): invention_base_runs(
                    conn, int(oc["blueprint_type_id"]), int(src["t1_blueprint_type_id"])
                )
                for oc in src["outcomes"]
            }
            if src
            else {}
        )
    return bp_id, src, copy_limit, base_runs


def _fmt_isk(value: float) -> str:
    return f"{value:,.0f}" if value else "—"


def _fmt_duration(seconds: float) -> str:
    total = int(seconds or 0)
    if total <= 0:
        return "—"
    d, rem = divmod(total, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    return f"{d}d{h}h{m}m" if d else (f"{h}h{m}m" if h else f"{m}m")


def _classify_blueprint(conn: Any, bp_id: int) -> str:
    if resolve_invention_source(conn, bp_id) is not None:
        return "invention"
    row = conn.execute(
        "SELECT 1 FROM blueprint_activities WHERE blueprint_type_id = ? AND activity = 'reaction' LIMIT 1",
        (bp_id,),
    ).fetchone()
    if row:
        return "reaction"
    row = conn.execute(
        "SELECT 1 FROM blueprint_activities WHERE blueprint_type_id = ? AND activity = 'copying' LIMIT 1",
        (bp_id,),
    ).fetchone()
    return "copying" if row else "unknown"


def _fetch_market_prices(conn: Any, type_ids: list[int]) -> dict[int, float]:
    prices: dict[int, float] = {}
    for tid in {t for t in type_ids if t}:
        row = conn.execute(
            "SELECT adjusted_price, sell_price, buy_price FROM market_prices "
            "WHERE type_id = ? ORDER BY (adjusted_price > 0) DESC, fetch_time DESC LIMIT 1",
            (tid,),
        ).fetchone()
        if row:
            prices[tid] = float(row[0] or 0) or float(row[1] or 0) or float(row[2] or 0)
    return prices


def _fetch_blueprint_materials(conn: Any, bp_id: int, activity: str) -> list[tuple[int, int]]:
    return [
        (int(r[0]), int(r[1] or 0))
        for r in conn.execute(
            "SELECT material_type_id, quantity FROM blueprint_materials WHERE blueprint_type_id = ? AND activity = ?",
            (bp_id, material_activity(activity)),
        ).fetchall()
    ]


def _format_material_lines(conn: Any, mats: list[tuple[int, int]], prices: dict[int, float], n: int) -> str:
    if not mats:
        return "（无材料）"
    lines = []
    for mid, qty in mats:
        row = conn.execute("SELECT zh_name FROM item WHERE type_id = ?", (mid,)).fetchone()
        name = (row[0] if row else None) or str(mid)
        total = qty * n
        lines.append(f"{name} ×{total:,} @ {prices.get(mid, 0):,.0f} = {total * prices.get(mid, 0):,.0f}")
    return "\n".join(lines)


def _build_copying_rows(conn: Any, db: Any, bp_id: int) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []

    def row(label: str, value: str, *, accent: bool = False) -> None:
        fields.append({"label": label, "value": value, "strong": accent})

    act = conn.execute(
        f"SELECT time, {max_production_limit_column(conn)} FROM blueprint_activities "
        "WHERE blueprint_type_id = ? AND activity = 'copying' LIMIT 1",
        (bp_id,),
    ).fetchone()
    if act is None:
        row("说明", "该蓝图没有拷贝活动（既非发明产物，也不可拷贝）。")
        return fields
    base_time, limit = int(act[0] or 0), max(1, int(act[1] or 1))
    mats = _fetch_blueprint_materials(conn, bp_id, "copying")
    prices = _fetch_market_prices(conn, [m for m, _q in mats])
    sci = float(get_system_cost_index(None, "copying", _db=db) or 0.0)
    cost = copying_plan_cost(materials=mats, prices=prices, sci=sci, total_copy_runs=limit, copies=1)

    row("类型", "T1 / 可拷贝蓝图")
    row("每份流程上限", f"{limit:,}（蓝图拷贝活动的最大授权流程）")
    row("单次拷贝时长", _fmt_duration(base_time))
    row("拷贝材料", _format_material_lines(conn, mats, prices, limit))
    row("材料成本", f"{_fmt_isk(cost['material_cost'])} ISK")
    row("安装费", f"{_fmt_isk(cost['fee'])} ISK（含 SCI {sci:g}）")
    row("单份总成本", f"{_fmt_isk(cost['total_cost'])} ISK（{limit:,} 流程）", accent=True)

    outs = conn.execute(
        "SELECT product_type_id, probability FROM blueprint_products "
        "WHERE activity = 'invention' AND blueprint_type_id = ? ORDER BY product_type_id",
        (bp_id,),
    ).fetchall()
    if outs:
        lines = []
        for pid, prob in outs:
            item_row = conn.execute("SELECT zh_name FROM item WHERE type_id = ?", (pid,)).fetchone()
            lines.append(f"{(item_row[0] if item_row else None) or pid}（基础成功率 {(prob or 0) * 100:.0f}%）")
        row("可发明出", "\n".join(lines))
    return fields


def _build_invention_rows(conn: Any, db: Any, bp_id: int) -> list[dict[str, Any]]:
    from domain.research import DECRYPTORS, invention_output_me_te, invention_output_runs

    fields: list[dict[str, Any]] = []

    def row(label: str, value: str, *, accent: bool = False) -> None:
        fields.append({"label": label, "value": value, "strong": accent})

    src = resolve_invention_source(conn, bp_id)
    if src is None:
        row("说明", "未找到发明来源。")
        return fields
    t1_bp = int(src["t1_blueprint_type_id"])
    row("类型", "T2/T3 蓝图（由发明产出）")
    row("发明来源", src["t1_name"])
    row("T1 拷贝上限", f"{src['t1_copy_limit']:,} 流程 / 份")

    mats = _fetch_blueprint_materials(conn, t1_bp, "invention")
    prices = _fetch_market_prices(conn, [m for m, _q in mats] + list(DECRYPTORS))
    sci = float(get_system_cost_index(None, "invention", _db=db) or 0.0)

    rows: list[str] = []
    for oc in src["outcomes"]:
        bid = int(oc["blueprint_type_id"])
        base_runs = invention_base_runs(conn, bid, t1_bp)
        cost = invention_plan_cost(
            base_probability=float(oc["base_probability"]),
            materials=mats,
            prices=prices,
            sci=sci,
            base_runs=base_runs,
            output_runs_needed=base_runs,
        )
        mark = "← 本蓝图" if bid == bp_id else ""
        rows.append(
            f"{oc['name']}{mark}：基础 {(oc['base_probability'] or 0) * 100:.0f}%"
            f" / 产出 {cost['runs_per_bpc']} 流程 / 单位成本 {_fmt_isk(cost['bpc_unit_cost'])}"
        )
    row("可能产物", "\n".join(rows) if rows else "—")

    base_runs = invention_base_runs(conn, bp_id, t1_bp)
    row("数据核心（每尝试）", _format_material_lines(conn, mats, prices, 1))
    row("产出 ME/TE（无解码器）", "ME {} / TE {}".format(*invention_output_me_te(None)))

    dec_lines = []
    for tid, decryptor in DECRYPTORS.items():
        if prices.get(tid):
            out_runs = invention_output_runs(base_runs, decryptor)
            me, te = invention_output_me_te(decryptor)
            dec_lines.append(
                f"{decryptor.name}：×{decryptor.prob_mult:g} / {out_runs} 流程 / "
                f"ME{me}-TE{te} / {_fmt_isk(prices[tid])}"
            )
    row("解码器选项", "\n".join(dec_lines) if dec_lines else "（无价格数据）")
    return fields


def build_research_cost_rows(db: Any, bp_id: int) -> list[dict[str, Any]]:
    """查询并构建研究分析弹窗的展示行 `[{label, value, strong}]`。"""
    with db.connect("bp", "ref", "mkt") as conn:
        kind = _classify_blueprint(conn, int(bp_id))
        if kind == "reaction":
            return [{"label": "说明", "value": "反应公式不可拷贝、发明或研究，只能直接跑反应作业。", "strong": False}]
        if kind == "invention":
            return _build_invention_rows(conn, db, int(bp_id))
        return _build_copying_rows(conn, db, int(bp_id))
