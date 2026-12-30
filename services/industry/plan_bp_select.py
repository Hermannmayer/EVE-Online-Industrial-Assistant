"""从 user_blueprints 挑选最优库存蓝图叶模块（零服务层循环依赖）。"""

from __future__ import annotations

from sqlite3 import Connection


def best_inventory_blueprint(conn: Connection, blueprint_type_id: int) -> dict | None:
    """从 user_blueprints 挑 ME 最优的库存蓝图 → {me_level, te_level}；无则 None。

    BPO 优先 → ME 高者优先 → TE 高者优先。
    """
    row = conn.execute(
        "SELECT me_level, te_level FROM user.user_blueprints WHERE blueprint_type_id=? "
        "ORDER BY is_bpo DESC, me_level DESC, te_level DESC LIMIT 1",
        (blueprint_type_id,),
    ).fetchone()
    if not row:
        return None
    return {"me_level": int(row[0]), "te_level": int(row[1])}


__all__ = ["best_inventory_blueprint"]
