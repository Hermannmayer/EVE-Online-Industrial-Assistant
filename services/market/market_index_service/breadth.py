"""最新交易日的市场广度统计。"""

from __future__ import annotations

from services.infra.database_manager import get_db
from services.market.market_index_service.data_access import _last_history_day, _table_exists

from .constants import JITA_RID, RETURN_GAP_DAYS


def get_breadth(region_id: int = JITA_RID, _db=None) -> dict:
    """最新交易日的市场广度：`{date,advancers,decliners,unchanged,turnover}`。

    统计口径：当日有成交均价、且此前有过成交的 type；`turnover` = 当日 Σ(volume × average)。
    没有数据 → 所有字段 `None`（不用 0 冒充）。
    """
    empty = {"date": None, "advancers": None, "decliners": None, "unchanged": None, "turnover": None}
    conn_mgr = _db or get_db()
    # 用**已补齐的成交锚点日**（不是各 type 自己最新的那天）：ESI 的尾部残缺日只有几百个
    # type 有数据，按它统计会把涨跌家数从 2,300+ 掉到 399，量价背离也跟着假报
    # （见 `COVERAGE_RATIO`）。
    anchor = _last_history_day(conn_mgr, region_id)
    if anchor is None:
        return empty
    latest = anchor.isoformat()

    with conn_mgr.connect("mkt") as conn:
        if not _table_exists(conn, "price_history"):
            return empty
        # ⚠️ 三个坑都踩过（实测真实库 116 万行）：
        # 1. `ROW_NUMBER() OVER (PARTITION BY type_id ...)`：加了 `(region_id, date)` 索引后改走
        #    「扫索引 + 临时 B 树排序」，`get_breadth` 从 2.04s 恶化到 10.16s；
        # 2. 「前一次观测」写成不限期窗口的 `GROUP BY type_id` 子查询：11.8s；
        # 3. 写成 `prev_days ⋈ cur ⋈ prev` 的 join：优化器会拿 `prev` 当驱动表并丢掉日期约束
        #    （`SEARCH prev ... (region_id=?)` = 扫该区域全部 110 万行 + 逐行主键探测），17.4~28.4s，
        #    连 `MATERIALIZED` 也治不住。
        # 正解 = **相关标量子查询**：`cur` 走 (region_id, date) 索引（当日 2,926 行），
        # 每个 type 再用主键 `(type_id, region_id, date)` 做一次倒序范围扫取前一次观测，
        # 并限制在 `RETURN_GAP_DAYS` 天内（日度广度不该拿一个月前的价格比）。实测 **0.05s**。
        rows = conn.execute(
            """SELECT cur.type_id, cur.average, cur.volume,
                      (SELECT p.average FROM price_history p
                        WHERE p.type_id = cur.type_id AND p.region_id = cur.region_id
                          AND p.date < cur.date AND p.date >= date(cur.date, ?)
                        ORDER BY p.date DESC LIMIT 1) AS prev
               FROM price_history cur
               WHERE cur.region_id = ? AND cur.date = ?""",
            (f"-{RETURN_GAP_DAYS} days", region_id, latest),
        ).fetchall()
    if not rows:
        return empty

    advancers = decliners = unchanged = 0
    turnover = 0.0
    for _tid, average, volume, prior in rows:  # 列序与 SELECT 一致：type_id, average, volume, prev
        now = float(average or 0.0)
        turnover += now * float(volume or 0)
        if prior is None:
            continue  # 30 天内没有前一次观测 → 算不出涨跌方向，只计成交额
        before = float(prior or 0.0)
        if now > before:
            advancers += 1
        elif now < before:
            decliners += 1
        else:
            unchanged += 1

    return {
        "date": latest,
        "advancers": advancers,
        "decliners": decliners,
        "unchanged": unchanged,
        "turnover": turnover,
    }
