"""研究成本计算 — 拷贝(copying) / 发明(invention) 成本。

- T1 物品：拷贝成本 = Σ(拷贝材料×单价) + 安装费（EIV × SCI(copying) × 结构 + 税 + SCC）。
- T2/T3 物品：发明成本 = Σ(数据核心 invention 材料×单价) + 安装费（SCI(invention)）÷ 成功率。
- 蓝图原图 / 无制造蓝图：返回 None（不写成本）。

蓝图数据经传入的 conn（ref/bp 主库）；物品价格（adjusted_price）从 mkt 库独立查询。
"""

from __future__ import annotations

from sqlite3 import Connection

from core.constants import DEFAULT_SYSTEM_COST_INDEX
from core.container import get_container
from core.logger import log
from core.sql_utils import chunked, in_placeholders
from domain.formulas import calc_job_cost_fees
from services.infra import user_settings

# 默认参数：Jita 标准结构（Upwell 默认 1.0）、NPC 设施税率、Omega（无 Alpha 税）
_STRUCTURE_MULT = 1.0
_FACILITY_TAX = 0.0025
_JITA_SYSTEM_ID = 30000142


def _default_research_system_id() -> int:
    """默认科研机库所在星系；未配置 → 默认制造材料机库 → Jita。

    星系在「机库设置」对话框配置（hangars.solar_system_id），研究/制造设施跟随该星系 SCI。
    """
    try:
        settings = user_settings.load_settings()
    except Exception:
        # 吞的是 settings 文件读/解析异常：回退 Jita 是既有行为
        log.warning("读取用户设置失败，按默认研究星系处理", exc_info=True)
        settings = {}
    for key in ("default_research_hangar_id", "default_mat_hangar_id"):
        hid = settings.get(key)
        if not hid:
            continue
        try:
            with get_container().db.connect("user") as conn:
                row = conn.execute("SELECT solar_system_id FROM hangars WHERE id=?", (hid,)).fetchone()
            if row and row[0]:
                return int(row[0])
        except Exception:
            # 吞的是单次 sqlite 查询异常：换下一个候选机库继续
            log.debug("按机库 id 查星系失败，尝试下一个设置键 hid=%s", hid, exc_info=True)
            continue
    return _JITA_SYSTEM_ID


def _installation_fee(activity: str, job_value: float, solar_system_id: int | None, sci: float | None = None) -> float:
    """研究活动安装费 = job value × SCI(活动, 设施星系) × 结构 + 税 + SCC。

    ``job_value`` 由调用方按官方口径算出（拷贝/研究 = 2%×EIV(制造投入)；
    发明 = 2%×EIV(T2 制造投入)），不是科学材料本身的 EIV。

    SCI 从 reference.db 按设施星系查询；未提供星系时回退默认科研机库星系。
    ``sci`` 已给出时跳过查询 —— 批量调用方一次解析好整批复用，避免每件重查。
    """
    if sci is None:
        default_sci = DEFAULT_SYSTEM_COST_INDEX
        sid = int(solar_system_id) if solar_system_id else _default_research_system_id()
        try:
            with get_container().db.connect("ref") as conn:
                row = conn.execute(
                    "SELECT cost_index FROM industry_system_costs WHERE solar_system_id=? AND activity=? LIMIT 1",
                    (sid, activity),
                ).fetchone()
            if row and row[0]:
                default_sci = float(row[0])
        except Exception:
            # 吞的是 sqlite 查询异常：用模块默认 SCI 是既有兜底
            log.debug("默认 SCI 查询失败，使用兜底值", exc_info=True)
            pass
        sci = default_sci
    fees = calc_job_cost_fees(job_value, sci, _STRUCTURE_MULT, _FACILITY_TAX)
    return float(fees["total_fee"])


def _batch_installation_sci(solar_system_id: int | None) -> dict[str, float]:
    """整批共用的 SCI：星系解析 + 两个活动各查一次（原来每个物品都要重查这两条）。"""
    sid = int(solar_system_id) if solar_system_id else _default_research_system_id()
    sci: dict[str, float] = {}
    try:
        with get_container().db.connect("ref") as conn:
            for activity in ("copying", "invention"):
                row = conn.execute(
                    "SELECT cost_index FROM industry_system_costs WHERE solar_system_id=? AND activity=? LIMIT 1",
                    (sid, activity),
                ).fetchone()
                if row and row[0]:
                    sci[activity] = float(row[0])
    except Exception:
        # 吞的是 sqlite 查询异常：SCI 留空由调用方默认值兜底
        log.debug("批量 SCI 查询失败，按默认值处理", exc_info=True)
        pass  # SCI 查不到 → 用默认值（与单件路径一致）
    return sci


def _prices(type_ids: list[int]) -> dict[int, float]:
    """批量取 adjusted_price（用于 EIV）；缺失按 0。"""
    ids = list(dict.fromkeys(t for t in type_ids if t))
    if not ids:
        return {}
    result: dict[int, float] = {}
    with get_container().db.connect("mkt") as conn:
        for batch in chunked(ids):
            ph = in_placeholders(len(batch))
            for r in conn.execute(
                f"SELECT type_id, adjusted_price FROM market_prices WHERE type_id IN ({ph}) AND adjusted_price > 0",
                batch,
            ).fetchall():
                result[r[0]] = float(r[1])
    return result


def _market_prices(type_ids: list[int]) -> dict[int, float]:
    """批量取材料实际市价（优先 Jita sell_price，缺失回退 adjusted_price）。"""
    from core.constants import TRADE_HUB_IDS

    ids = list(dict.fromkeys(t for t in type_ids if t))
    if not ids:
        return {}
    jita_rid = TRADE_HUB_IDS["Jita"]
    result: dict[int, float] = {}
    try:
        with get_container().db.connect("mkt") as conn:
            for batch in chunked(ids):
                ph = in_placeholders(len(batch))
                for r in conn.execute(
                    f"SELECT type_id, sell_price, adjusted_price FROM market_prices "
                    f"WHERE region_id = ? AND type_id IN ({ph})",
                    [jita_rid, *batch],
                ).fetchall():
                    sell = float(r[1] or 0)
                    adj = float(r[2] or 0)
                    if sell > 0:
                        result[r[0]] = sell
                    elif adj > 0:
                        result[r[0]] = adj
    except Exception:
        log.debug("services/research_calculator.py:144 suppressed exception", exc_info=True)
        return {}
    return result


def _material_cost(conn: Connection, prices: dict[int, float], blueprint_type_id: int, activity: str) -> float:
    """蓝图某活动的材料总价（调整价 × 数量）。"""
    rows = conn.execute(
        "SELECT material_type_id, quantity FROM blueprint_materials WHERE blueprint_type_id=? AND activity=?",
        (blueprint_type_id, activity),
    ).fetchall()
    total = 0.0
    for mat_id, qty in rows:
        total += prices.get(mat_id, 0.0) * float(qty or 0)
    return total


def _manufacturing_eiv(conn: Connection, prices: dict[int, float], blueprint_type_id: int) -> float:
    """该蓝图**制造投入**的 EIV（安装费 job value 的官方基数，审计 01-7）。"""
    rows = conn.execute(
        "SELECT material_type_id, quantity FROM blueprint_materials "
        "WHERE blueprint_type_id=? AND activity='manufacturing'",
        (blueprint_type_id,),
    ).fetchall()
    return sum(prices.get(mat_id, 0.0) * float(qty or 0) for mat_id, qty in rows)


def research_cost_for_item(bp_conn: Connection, type_id: int, *, solar_system_id: int | None = None) -> float | None:
    """单个物品的研究成本（拷贝或发明）；原图/无蓝图 → None。"""
    return research_costs_batch(bp_conn, [type_id], solar_system_id=solar_system_id).get(type_id)


def research_costs_batch(
    bp_conn: Connection,
    type_ids: list[int],
    *,
    solar_system_id: int | None = None,
) -> dict[int, float | None]:
    """批量计算物品研究成本 {type_id: cost|None}（避免 N+1）。

    Args:
        bp_conn: blueprint.db 连接（blueprint_products/activities/materials 表）
        type_ids: 物品 type_id 列表
        solar_system_id: 设施所在星系（SCI 依据）；None → 默认科研机库星系 → Jita

    规则:
        - 物品是蓝图原图（自身在 blueprint_activities）→ None。
        - 无制造蓝图 → None。
        - T1（制造蓝图非发明产物）→ 拷贝成本。
        - T2/T3（制造蓝图是 invention 产物）→ 发明成本。
    """
    ids = [t for t in type_ids if t]
    if not ids:
        return {}
    unique_ids = list(dict.fromkeys(ids))
    # 物品 → 制造蓝图
    prod_bp = []
    for batch in chunked(unique_ids):
        ph = in_placeholders(len(batch))
        prod_bp.extend(
            bp_conn.execute(
                f"SELECT product_type_id, blueprint_type_id FROM blueprint_products "
                f"WHERE activity='manufacturing' AND product_type_id IN ({ph})",
                batch,
            ).fetchall()
        )
    prod_to_bp: dict[int, int] = {}
    for prod_id, bp_id in prod_bp:
        if prod_id and bp_id and int(prod_id) not in prod_to_bp:
            prod_to_bp[int(prod_id)] = int(bp_id)
    # 物品自身是否蓝图原图
    bp_self: set[int] = set()
    for batch in chunked(unique_ids):
        ph = in_placeholders(len(batch))
        bp_self.update(
            r[0]
            for r in bp_conn.execute(
                f"SELECT blueprint_type_id FROM blueprint_activities WHERE blueprint_type_id IN ({ph})", batch
            ).fetchall()
        )
    # 发明产物集合（T2/T3 判定）：invention 产物的 product_type_id 是 T2/T3 蓝图 type_id
    bp_ids = list(dict.fromkeys(prod_to_bp.values()))
    inv_bps: dict[int, tuple[int, float]] = {}
    if bp_ids:
        bp_cols = {r[1] for r in bp_conn.execute("PRAGMA table_info(blueprint_products)").fetchall()}
        prob_expr = "probability" if "probability" in bp_cols else "1.0"
        for batch in chunked(bp_ids):
            bp_ph = in_placeholders(len(batch))
            for t2_bp_id, t1_bp_id, prob in bp_conn.execute(
                f"SELECT product_type_id, blueprint_type_id, {prob_expr} FROM blueprint_products "
                f"WHERE activity='invention' AND product_type_id IN ({bp_ph})",
                batch,
            ).fetchall():
                if int(t2_bp_id) not in inv_bps:
                    inv_bps[int(t2_bp_id)] = (int(t1_bp_id), float(prob) if prob is not None else 1.0)
    # 材料 id（拷贝/发明活动）一并取价；按制造蓝图 id 与 T1 发明蓝图 id 查
    inv_t1_ids = {t1_bp_id for t1_bp_id, _ in inv_bps.values()}
    mat_bp_ids = set(bp_ids) | inv_t1_ids
    mat_ids: set[int] = set()
    if mat_bp_ids:
        for batch in chunked(list(mat_bp_ids)):
            mat_ph = in_placeholders(len(batch))
            mat_ids.update(
                r[0]
                for r in bp_conn.execute(
                    f"SELECT material_type_id FROM blueprint_materials "
                    f"WHERE activity IN ('copying','invention','manufacturing') AND blueprint_type_id IN ({mat_ph})",
                    batch,
                ).fetchall()
            )
    all_price_ids = list(set(ids) | mat_ids)
    prices = _prices(all_price_ids)
    mat_prices = {**prices, **_market_prices(all_price_ids)}
    result: dict[int, float | None] = {}
    sci = _batch_installation_sci(solar_system_id)  # 整批一次，不随循环重查
    for tid in ids:
        if tid in bp_self:
            result[tid] = None  # 蓝图原图不写成本
            continue
        bp_id = prod_to_bp.get(tid)
        if not bp_id:
            result[tid] = None  # 无制造蓝图
            continue
        if bp_id in inv_bps:
            # T2/T3 → 单流程发明分摊成本 = (数据核心市价 + 安装费) / 成功率 / 单张产出流程数
            # 安装费 job value = 2%×EIV(T2 成品的制造投入)（官方口径，审计 01-7）。
            t1_bp_id, probability = inv_bps[bp_id]
            mat = _material_cost(bp_conn, mat_prices, t1_bp_id, "invention")
            job_value = 0.02 * _manufacturing_eiv(bp_conn, prices, bp_id)
            fee = _installation_fee("invention", job_value, solar_system_id, sci.get("invention"))
            runs_row = bp_conn.execute(
                "SELECT quantity FROM blueprint_products WHERE blueprint_type_id=? AND activity='invention' AND product_type_id=? LIMIT 1",
                (t1_bp_id, bp_id),
            ).fetchone()
            runs_per_bpc = max(1, int(runs_row[0] or 1)) if runs_row else 1
            result[tid] = round((mat + fee) / max(probability, 0.01) / runs_per_bpc, 2)
        else:
            # T1 → 拷贝成本 = 拷贝材料 + 安装费（单份拷贝）
            # 安装费 job value = 2%×EIV(该蓝图制造投入)（官方拷贝费公式 ×0.02）
            mat = _material_cost(bp_conn, mat_prices, bp_id, "copying")
            job_value = 0.02 * _manufacturing_eiv(bp_conn, prices, bp_id)
            fee = _installation_fee("copying", job_value, solar_system_id, sci.get("copying"))
            result[tid] = round(mat + fee, 2)
    return result
