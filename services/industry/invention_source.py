"""T2/T3 蓝图发明来源反查叶模块（零业务层循环依赖）。"""

from __future__ import annotations

from typing import Any


def max_production_limit_column(conn) -> str:
    """blueprint_activities 的 max_production_limit 取值表达式；旧蓝图缓存库缺该列时回退为 0。"""
    columns = {str(r[1]) for r in conn.execute("PRAGMA table_info(blueprint_activities)")}
    return "max_production_limit" if "max_production_limit" in columns else "0"


def resolve_invention_source(conn, blueprint_type_id: int) -> dict[str, Any] | None:
    """给定 T2/T3 蓝图，反查它的发明来源与全部可能的产物。"""
    t1 = conn.execute(
        "SELECT bp.blueprint_type_id FROM blueprint_products bp "
        "JOIN blueprint_activities ba ON ba.blueprint_type_id = bp.blueprint_type_id "
        "AND ba.activity = bp.activity "
        "WHERE bp.activity = 'invention' AND bp.product_type_id = ? LIMIT 1",
        (blueprint_type_id,),
    ).fetchone()
    if not t1:
        return None
    t1_bp = int(t1[0])
    outcome_rows = conn.execute(
        "SELECT product_type_id, probability FROM blueprint_products "
        "WHERE activity = 'invention' AND blueprint_type_id = ? ORDER BY product_type_id",
        (t1_bp,),
    ).fetchall()
    t1_row = conn.execute("SELECT zh_name FROM item WHERE type_id = ?", (t1_bp,)).fetchone()
    t1_name = (t1_row[0] if t1_row else None) or str(t1_bp)
    outcomes: list[dict[str, Any]] = []
    for _bp, prob in outcome_rows:
        bp_id = int(_bp)
        row = conn.execute("SELECT zh_name FROM item WHERE type_id = ?", (bp_id,)).fetchone()
        outcomes.append(
            {
                "blueprint_type_id": bp_id,
                "name": (row[0] if row else None) or str(bp_id),
                "base_probability": float(prob or 0.0),
            }
        )
    limit = conn.execute(
        f"SELECT {max_production_limit_column(conn)} FROM blueprint_activities "
        "WHERE blueprint_type_id = ? AND activity = 'copying' LIMIT 1",
        (t1_bp,),
    ).fetchone()
    return {
        "t1_blueprint_type_id": t1_bp,
        "t1_name": t1_name,
        "outcomes": outcomes,
        "t1_copy_limit": int(limit[0] or 0) if limit else 0,
    }


__all__ = ["max_production_limit_column", "resolve_invention_source"]
