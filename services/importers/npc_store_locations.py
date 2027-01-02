"""NPC 空间站查询服务：LP 商店兑换地点、原图（BPO）市场分类树与 NPC 卖家。"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import deque
from pathlib import Path
from typing import Any

from core.constants import HUB_NAMES, TRADE_HUB_SYSTEM_IDS
from core.logger import log
from core.paths import data_dir
from services.infra.database_manager import get_db
from services.infra.ui_text import is_english
from services.market.logistics_routing import HIGHSEC_MIN_SECURITY, compute_jumps

#: EVE SDE stationServices.yaml: 7 = Market（市场），25 = Loyalty Point Store（忠诚点商店）
SERVICE_ID_MARKET = 7
SERVICE_ID_LP_STORE = 25

#: 默认起点星系（Jita）
DEFAULT_ORIGIN_SYSTEM_ID = 30000142

#: EVE 市场树「蓝图和反应」根节点 ID
BLUEPRINTS_ROOT_MARKET_GROUP_ID = 2

#: 无 market_group_id 的官售原图归属虚拟分组 ID
UNCATEGORIZED_MARKET_GROUP_ID = -1

_SEED_LOCK = threading.Lock()
_SEED_CHECKED_DB_KEYS: set[str] = set()


def _seed_json_candidates() -> list[Path]:
    """返回 `npc_bpo_sellers_seed.json` 的候选读取路径（优先运行目录，其次源码/打包只读目录）。"""
    repo_root = Path(__file__).resolve().parents[2]
    return [
        Path(data_dir()) / "npc_bpo_sellers_seed.json",
        repo_root / "data" / "npc_bpo_sellers_seed.json",
    ]


def _ref_table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    """检查数据库中是否存在指定表。"""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _ref_column_exists(conn: sqlite3.Connection, table_name: str, column_name: str) -> bool:
    """检查指定表是否包含某列。"""
    cols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}
    return column_name in cols


def ensure_npc_bpo_trade_data(_db=None) -> bool:
    """确保 `reference.db` 具备 `npc_corporation_trade` 表与 `item.base_price` 数据。

    若存量数据库尚未包含该表/列，则从内置 `data/npc_bpo_sellers_seed.json` 一次性惰性回填。
    返回 True 表示数据可用，False 表示缺少参考库或种子文件。
    """
    conn_mgr = _db or get_db()
    cache_key = str(getattr(conn_mgr, "db_path", lambda a: a)("ref"))
    with _SEED_LOCK:
        if cache_key in _SEED_CHECKED_DB_KEYS:
            return True
        try:
            with conn_mgr.connect("ref") as conn:
                if not _ref_table_exists(conn, "item"):
                    return False
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS npc_corporation_trade ("
                    "corporation_id INTEGER NOT NULL, "
                    "type_id INTEGER NOT NULL, "
                    "PRIMARY KEY (corporation_id, type_id))"
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_npc_corp_trade_type ON npc_corporation_trade(type_id)")
                if not _ref_column_exists(conn, "item", "base_price"):
                    conn.execute("ALTER TABLE item ADD COLUMN base_price REAL")

                trade_cnt = int(conn.execute("SELECT COUNT(*) FROM npc_corporation_trade").fetchone()[0])
                bp_cnt = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM item WHERE category_id = 9 AND base_price IS NOT NULL"
                    ).fetchone()[0]
                )
                if trade_cnt > 0 and bp_cnt > 0:
                    conn.commit()
                    _SEED_CHECKED_DB_KEYS.add(cache_key)
                    return True

                seed_path = next((p for p in _seed_json_candidates() if p.is_file()), None)
                if seed_path is None:
                    conn.commit()
                    return trade_cnt > 0

                payload = json.loads(seed_path.read_text(encoding="utf-8"))
                bpos = payload.get("bpos") if isinstance(payload, dict) else None
                if not isinstance(bpos, dict):
                    conn.commit()
                    return trade_cnt > 0

                trade_rows: list[tuple[int, int]] = []
                price_rows: list[tuple[float, int]] = []
                for raw_tid, entry in bpos.items():
                    if not isinstance(entry, list) or len(entry) < 2:
                        continue
                    tid = int(raw_tid)
                    base_price = float(entry[0] or 0.0)
                    corps = entry[1] if isinstance(entry[1], list) else []
                    if bp_cnt == 0 and base_price > 0:
                        price_rows.append((base_price, tid))
                    if trade_cnt == 0:
                        for cid in corps:
                            trade_rows.append((int(cid), tid))

                if trade_rows:
                    conn.executemany(
                        "INSERT OR IGNORE INTO npc_corporation_trade (corporation_id, type_id) VALUES (?, ?)",
                        trade_rows,
                    )
                if price_rows:
                    conn.executemany(
                        "UPDATE item SET base_price = ? WHERE type_id = ? AND base_price IS NULL",
                        price_rows,
                    )
                conn.commit()
                log.info(
                    "已从离线种子补齐原图 NPC 卖家数据：npc_corporation_trade=%s 条，item.base_price=%s 条",
                    len(trade_rows),
                    len(price_rows),
                )
                _SEED_CHECKED_DB_KEYS.add(cache_key)
                return True
        except Exception:
            log.warning("初始化 npc_corporation_trade / item.base_price 失败", exc_info=True)
            return False


def clear_npc_bpo_seed_cache() -> None:
    """清空 `ensure_npc_bpo_trade_data` 的进程内已检缓存（供测试隔离或重载 SDE 后调用）。"""
    with _SEED_LOCK:
        _SEED_CHECKED_DB_KEYS.clear()


def resolve_origin_system(
    region_id: int | None = None,
    origin_system_id: int | None = None,
    hangar_id: int | None = None,
    _db=None,
) -> tuple[int, str]:
    """根据 `origin_system_id`、机库星系 `hangar_id` 或市场枢纽 `region_id` 解析起点星系 ID 与名称。"""
    sys_id = int(origin_system_id) if origin_system_id and int(origin_system_id) > 0 else 0
    if sys_id <= 0 and hangar_id and int(hangar_id) > 0:
        try:
            from services.storage import inventory_manager

            h_sys = inventory_manager.get_hangar_system_id(int(hangar_id))
            if h_sys and int(h_sys) > 0:
                sys_id = int(h_sys)
        except Exception:
            log.debug("读取机库星系失败 hangar_id=%s", hangar_id, exc_info=True)
    if sys_id <= 0:
        hub_name = HUB_NAMES.get(int(region_id or 0))
        sys_id = TRADE_HUB_SYSTEM_IDS.get(hub_name or "Jita", DEFAULT_ORIGIN_SYSTEM_ID)

    conn_mgr = _db or get_db()
    sys_name = f"System #{sys_id}"
    try:
        with conn_mgr.connect("ref") as conn:
            if _ref_table_exists(conn, "solar_system"):
                row = conn.execute(
                    "SELECT solar_system_name FROM solar_system WHERE solar_system_id = ? LIMIT 1",
                    (sys_id,),
                ).fetchone()
                if row and row[0]:
                    sys_name = str(row[0])
    except Exception:
        log.debug("解析起点星系名称失败 sys_id=%s", sys_id, exc_info=True)
    return sys_id, sys_name


def _pick_localized(zh_name: str | None, en_name: str | None, fallback: str) -> str:
    """按当前界面语言优先选择中文或英文名称。"""
    zh = str(zh_name or "").strip()
    en = str(en_name or "").strip()
    if is_english():
        return en or zh or fallback
    return zh or en or fallback


def _security_band(sec: float) -> str:
    """按 EVE 高安阈值 0.45 分类安等区间：highsec / lowsec / nullsec。"""
    if sec >= HIGHSEC_MIN_SECURITY:
        return "highsec"
    if sec > 0.0:
        return "lowsec"
    return "nullsec"


def _region_sql_parts(conn: sqlite3.Connection) -> tuple[str, str]:
    """根据 reference.db 的 region 表结构返回 (region_select, region_join)。"""
    has_region = _ref_table_exists(conn, "region")
    has_region_zh = has_region and _ref_column_exists(conn, "region", "zh_name")
    if has_region_zh:
        return "r.zh_name AS region_zh, r.region_name AS region_en", "LEFT JOIN region r ON r.region_id = ss.region_id"
    if has_region:
        return "'' AS region_zh, r.region_name AS region_en", "LEFT JOIN region r ON r.region_id = ss.region_id"
    return "'' AS region_zh, '' AS region_en", ""


def _build_station_row(row: tuple[Any, ...], corp_id: int, corp_name: str) -> dict[str, Any]:
    """将 station 联表查询元组转换为标准前端空间站字典。"""
    sec = round(float(row[4] or 0.0), 2)
    return {
        "station_id": int(row[0]),
        "station_name": str(row[1] or f"Station #{row[0]}"),
        "solar_system_id": int(row[2]),
        "solar_system_name": str(row[3] or f"System #{row[2]}"),
        "security": sec,
        "security_band": _security_band(sec),
        "region_id": int(row[5] or 0),
        "region_name": _pick_localized(row[6], row[7], f"Region #{row[5] or 0}"),
        "corp_id": corp_id,
        "corp_name": corp_name,
        "highsec_jumps": None,
        "shortest_jumps": None,
    }


def _attach_jumps_and_sort(
    raw_rows: list[dict[str, Any]],
    origin_system_id: int,
    *,
    highsec_only: bool,
    limit: int,
) -> tuple[list[dict[str, Any]], int, int]:
    """为空间站行批量计算距起点星系的高安跳数与最短跳数，并返回 (排序截断列表, 总数, 高安数)。"""
    total = len(raw_rows)
    highsec_total = sum(1 for r in raw_rows if float(r["security"]) >= HIGHSEC_MIN_SECURITY)
    rows = [r for r in raw_rows if float(r["security"]) >= HIGHSEC_MIN_SECURITY] if highsec_only else list(raw_rows)

    jump_cache: dict[int, tuple[int | None, int | None]] = {}
    for r in rows:
        sid = int(r["solar_system_id"])
        if sid not in jump_cache:
            hs_jumps = (
                compute_jumps(origin_system_id, sid, mode="highsec")
                if float(r["security"]) >= HIGHSEC_MIN_SECURITY
                else None
            )
            sh_jumps = compute_jumps(origin_system_id, sid, mode="shortest")
            jump_cache[sid] = (hs_jumps, sh_jumps)
        hs_j, sh_j = jump_cache[sid]
        r["highsec_jumps"] = hs_j
        r["shortest_jumps"] = sh_j

    rows.sort(
        key=lambda x: (
            0 if x["highsec_jumps"] is not None else 1,
            x["highsec_jumps"] if x["highsec_jumps"] is not None else 9999,
            x["shortest_jumps"] if x["shortest_jumps"] is not None else 9999,
            -float(x["security"]),
            str(x["station_name"]),
        )
    )
    return rows[: max(1, int(limit))], total, highsec_total


def get_lp_corp_stations(
    corp_id: int,
    *,
    region_id: int = 10000002,
    origin_system_id: int | None = None,
    highsec_only: bool = False,
    limit: int = 150,
    _db=None,
) -> dict[str, Any]:
    """查询指定 NPC 军团全宇宙可兑换 LP 的空间站列表（按距起点枢纽跳数排序）。"""
    cid = int(corp_id)
    conn_mgr = _db or get_db()
    orig_sys_id, orig_sys_name = resolve_origin_system(region_id, origin_system_id, _db=conn_mgr)

    corp_name = f"Corp #{cid}"
    en_corp_name = corp_name
    raw_rows: list[dict[str, Any]] = []

    with conn_mgr.connect("ref") as conn:
        if _ref_table_exists(conn, "npc_corporation"):
            crow = conn.execute(
                "SELECT zh_name, en_name FROM npc_corporation WHERE corporation_id = ? LIMIT 1",
                (cid,),
            ).fetchone()
            if crow:
                en_corp_name = str(crow[1] or crow[0] or corp_name)
                corp_name = _pick_localized(crow[0], crow[1], corp_name)

        if _ref_table_exists(conn, "station") and _ref_table_exists(conn, "solar_system"):
            has_sos = _ref_table_exists(conn, "station_operation_service")
            region_select, region_join = _region_sql_parts(conn)
            base_select = f"""
                SELECT s.station_id, s.station_name, s.solar_system_id,
                       ss.solar_system_name, ss.security, ss.region_id, {region_select}
                FROM station s
                JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id
                {region_join}
            """
            if has_sos:
                fetched = conn.execute(
                    base_select
                    + " JOIN station_operation_service sos ON sos.operation_id = s.operation_id AND sos.service_id = ?"
                    + " WHERE s.corporation_id = ?",
                    (SERVICE_ID_LP_STORE, cid),
                ).fetchall()
                if not fetched:
                    fetched = conn.execute(base_select + " WHERE s.corporation_id = ?", (cid,)).fetchall()
            else:
                fetched = conn.execute(base_select + " WHERE s.corporation_id = ?", (cid,)).fetchall()

            for row in fetched:
                raw_rows.append(_build_station_row(row, cid, corp_name))

    stations, total, highsec_total = _attach_jumps_and_sort(
        raw_rows,
        orig_sys_id,
        highsec_only=highsec_only,
        limit=limit,
    )
    return {
        "corp_id": cid,
        "corp_name": corp_name,
        "en_corp_name": en_corp_name,
        "origin_system_id": orig_sys_id,
        "origin_system_name": orig_sys_name,
        "total_stations": total,
        "highsec_stations": highsec_total,
        "stations": stations,
    }


def _load_owned_bpo_ids(conn_mgr, hangar_id: int | None) -> set[int]:
    """查询指定机库（或全部机库）已拥有的 BPO 原图 `blueprint_type_id` 集合。"""
    if hangar_id is None or int(hangar_id) <= 0:
        return set()
    try:
        with conn_mgr.connect("user") as uconn:
            if not _ref_table_exists(uconn, "user_blueprints"):
                return set()
            rows = uconn.execute(
                "SELECT DISTINCT blueprint_type_id FROM user_blueprints WHERE hangar_id = ? AND COALESCE(is_copy, 0) = 0",
                (int(hangar_id),),
            ).fetchall()
            return {int(r[0]) for r in rows if r[0]}
    except Exception:
        log.debug("读取机库已有原图列表失败 hangar_id=%s", hangar_id, exc_info=True)
        return set()


def _resolve_bpo_from_product(conn_mgr, product_type_id: int) -> int | None:
    """若传入的是成品 `product_type_id`，尝试从 `blueprint.db` 反查对应 BPO `blueprint_type_id`。"""
    try:
        with conn_mgr.connect("bp") as bp_conn:
            if not _ref_table_exists(bp_conn, "blueprint_products"):
                return None
            cols = {str(r[1]) for r in bp_conn.execute("PRAGMA table_info(blueprint_products)").fetchall()}
            if "activity" in cols:
                row = bp_conn.execute(
                    "SELECT blueprint_type_id FROM blueprint_products "
                    "WHERE product_type_id = ? AND activity IN ('manufacturing', 'reaction') LIMIT 1",
                    (int(product_type_id),),
                ).fetchone()
            else:
                row = bp_conn.execute(
                    "SELECT blueprint_type_id FROM blueprint_products WHERE product_type_id = ? LIMIT 1",
                    (int(product_type_id),),
                ).fetchone()
            if row and row[0]:
                return int(row[0])
    except Exception:
        log.debug("从 blueprint_products 反查原图失败 product_type_id=%s", product_type_id, exc_info=True)
    return None


def _find_bpo_ids_by_product_query(conn_mgr, ref_conn: sqlite3.Connection, query: str) -> set[int]:
    """按成品中文/英文名反查对应的蓝图原图 `blueprint_type_id` 集合（零 N+1）。"""
    q = (query or "").strip()
    if len(q) < 2:
        return set()
    like = f"%{q}%"
    prod_rows = ref_conn.execute(
        "SELECT type_id FROM item WHERE category_id != 9 AND (zh_name LIKE ? OR en_name LIKE ?) LIMIT 120",
        (like, like),
    ).fetchall()
    prod_ids = [int(r[0]) for r in prod_rows if r[0]]
    if not prod_ids:
        return set()
    try:
        with conn_mgr.connect("bp") as bp_conn:
            if not _ref_table_exists(bp_conn, "blueprint_products"):
                return set()
            ph = ",".join("?" for _ in prod_ids)
            rows = bp_conn.execute(
                f"SELECT DISTINCT blueprint_type_id FROM blueprint_products WHERE product_type_id IN ({ph})",
                tuple(prod_ids),
            ).fetchall()
            return {int(r[0]) for r in rows if r[0]}
    except Exception:
        log.debug("按成品名反查原图失败 query=%s", q, exc_info=True)
        return set()


def get_bpo_npc_market_tree(_db=None) -> dict[str, Any]:
    """返回仅包含 NPC 官售原图（BPO）的多级 EVE 市场分类树及各节点原图汇总计数。"""
    conn_mgr = _db or get_db()
    if not ensure_npc_bpo_trade_data(_db=conn_mgr):
        return {"total_bpos": 0, "uncategorized_count": 0, "nodes": []}

    with conn_mgr.connect("ref") as conn:
        if not _ref_table_exists(conn, "market_tree"):
            total = int(
                conn.execute(
                    "SELECT COUNT(DISTINCT t.type_id) FROM npc_corporation_trade t "
                    "JOIN item i ON i.type_id = t.type_id WHERE i.category_id = 9"
                ).fetchone()[0]
            )
            return {"total_bpos": total, "uncategorized_count": total, "nodes": []}

        tree_rows = conn.execute(
            "SELECT market_group_id, parent_group_id, en_name, zh_name FROM market_tree"
        ).fetchall()
        tree_map: dict[int, tuple[int | None, str, str]] = {
            int(r[0]): (int(r[1]) if r[1] is not None else None, str(r[2] or ""), str(r[3] or "")) for r in tree_rows
        }

        leaf_counts_rows = conn.execute(
            """
            SELECT i.market_group_id, COUNT(DISTINCT t.type_id) AS cnt
            FROM npc_corporation_trade t
            JOIN item i ON i.type_id = t.type_id
            WHERE i.category_id = 9
            GROUP BY i.market_group_id
            """
        ).fetchall()

        total_bpos = 0
        uncategorized_count = 0
        agg_counts: dict[int, int] = {}

        for raw_mg, cnt_raw in leaf_counts_rows:
            cnt = int(cnt_raw or 0)
            total_bpos += cnt
            if raw_mg is None or int(raw_mg) not in tree_map:
                uncategorized_count += cnt
                continue
            cur: int | None = int(raw_mg)
            seen: set[int] = set()
            while cur is not None and cur in tree_map and cur not in seen:
                seen.add(cur)
                agg_counts[cur] = agg_counts.get(cur, 0) + cnt
                cur = tree_map[cur][0]

        # 去掉顶层“蓝图和反应 (2)”单根包装，直接把其子节点作为一级目录展示
        root_ids: list[int] = []
        children_map: dict[int, list[int]] = {}
        for mg_id in agg_counts:
            if mg_id == BLUEPRINTS_ROOT_MARKET_GROUP_ID:
                continue
            parent_id = tree_map[mg_id][0]
            if parent_id is None or parent_id == BLUEPRINTS_ROOT_MARKET_GROUP_ID or parent_id not in agg_counts:
                root_ids.append(mg_id)
            else:
                children_map.setdefault(parent_id, []).append(mg_id)

        def _sort_ids(ids: list[int]) -> list[int]:
            return sorted(
                ids,
                key=lambda x: (-agg_counts.get(x, 0), _pick_localized(tree_map[x][2], tree_map[x][1], str(x))),
            )

        nodes: list[dict[str, Any]] = []

        def _emit(mg_id: int, parent_out: int | None, depth: int) -> None:
            _, en, zh = tree_map[mg_id]
            child_list = _sort_ids(children_map.get(mg_id, []))
            nodes.append(
                {
                    "market_group_id": mg_id,
                    "parent_group_id": parent_out,
                    "name": _pick_localized(zh, en, f"Group #{mg_id}"),
                    "en_name": en or zh or f"Group #{mg_id}",
                    "count": agg_counts.get(mg_id, 0),
                    "depth": depth,
                    "has_children": len(child_list) > 0,
                }
            )
            for cid in child_list:
                _emit(cid, mg_id, depth + 1)

        for rid in _sort_ids(root_ids):
            _emit(rid, None, 0)

        if uncategorized_count > 0:
            nodes.append(
                {
                    "market_group_id": UNCATEGORIZED_MARKET_GROUP_ID,
                    "parent_group_id": None,
                    "name": "Other Blueprints" if is_english() else "其他原图",
                    "en_name": "Other Blueprints",
                    "count": uncategorized_count,
                    "depth": 0,
                    "has_children": False,
                }
            )

    return {
        "total_bpos": total_bpos,
        "uncategorized_count": uncategorized_count,
        "nodes": nodes,
    }


def _collect_descendant_market_groups(conn: sqlite3.Connection, root_mg_id: int) -> list[int]:
    """收集 `market_tree` 中指定分类及其全部后代 `market_group_id`。"""
    if not _ref_table_exists(conn, "market_tree"):
        return [root_mg_id]
    children: dict[int, list[int]] = {}
    for mg_id, parent_id in conn.execute("SELECT market_group_id, parent_group_id FROM market_tree").fetchall():
        if parent_id is not None:
            children.setdefault(int(parent_id), []).append(int(mg_id))
    result: list[int] = []
    q: deque[int] = deque([int(root_mg_id)])
    seen: set[int] = set()
    while q:
        cur = q.popleft()
        if cur in seen:
            continue
        seen.add(cur)
        result.append(cur)
        for nxt in children.get(cur, ()):
            if nxt not in seen:
                q.append(nxt)
    return result


def _load_bpo_seller_detail(
    conn: sqlite3.Connection,
    bpo_type_id: int,
    origin_system_id: int,
    *,
    highsec_only: bool,
    station_limit: int,
    owned_bpo_ids: set[int],
) -> dict[str, Any] | None:
    """查询单张 BPO 原图的 NPC 官价、售卖军团及开放市场服务的 NPC 空间站列表。"""
    item_row = conn.execute(
        "SELECT type_id, zh_name, en_name, COALESCE(base_price, 0.0), market_group_id "
        "FROM item WHERE type_id = ? LIMIT 1",
        (int(bpo_type_id),),
    ).fetchone()
    if not item_row:
        return None

    corp_rows = conn.execute(
        """
        SELECT t.corporation_id, nc.zh_name, nc.en_name
        FROM npc_corporation_trade t
        LEFT JOIN npc_corporation nc ON nc.corporation_id = t.corporation_id
        WHERE t.type_id = ?
        ORDER BY t.corporation_id
        """,
        (int(bpo_type_id),),
    ).fetchall()
    if not corp_rows:
        return None

    corps_map: dict[int, dict[str, Any]] = {}
    for crow in corp_rows:
        cid = int(crow[0])
        corps_map[cid] = {
            "corp_id": cid,
            "corp_name": _pick_localized(crow[1], crow[2], f"Corp #{cid}"),
            "en_corp_name": str(crow[2] or crow[1] or f"Corp #{cid}"),
            "station_count": 0,
        }

    corp_ids = list(corps_map.keys())
    ph = ",".join("?" for _ in corp_ids)
    has_sos = _ref_table_exists(conn, "station_operation_service")
    region_select, region_join = _region_sql_parts(conn)

    raw_rows: list[dict[str, Any]] = []
    if _ref_table_exists(conn, "station") and _ref_table_exists(conn, "solar_system"):
        sql = f"""
            SELECT s.station_id, s.station_name, s.solar_system_id,
                   ss.solar_system_name, ss.security, ss.region_id,
                   {region_select}, s.corporation_id
            FROM station s
            JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id
            {region_join}
            {"JOIN station_operation_service sos ON sos.operation_id = s.operation_id AND sos.service_id = ?" if has_sos else ""}
            WHERE s.corporation_id IN ({ph})
        """
        params: tuple[Any, ...] = (SERVICE_ID_MARKET, *corp_ids) if has_sos else tuple(corp_ids)
        for row in conn.execute(sql, params).fetchall():
            cid = int(row[8])
            if cid in corps_map:
                corps_map[cid]["station_count"] += 1
            cname = corps_map[cid]["corp_name"] if cid in corps_map else f"Corp #{cid}"
            raw_rows.append(_build_station_row(row, cid, cname))

    stations, total_stations, highsec_stations = _attach_jumps_and_sort(
        raw_rows,
        origin_system_id,
        highsec_only=highsec_only,
        limit=station_limit,
    )
    corps_list = sorted(corps_map.values(), key=lambda x: (-int(x["station_count"]), str(x["corp_name"])))
    tid = int(item_row[0])
    return {
        "type_id": tid,
        "name": _pick_localized(item_row[1], item_row[2], f"Blueprint #{tid}"),
        "en_name": str(item_row[2] or item_row[1] or f"Blueprint #{tid}"),
        "base_price": round(float(item_row[3] or 0.0), 2),
        "market_group_id": int(item_row[4]) if item_row[4] is not None else None,
        "owned_in_hangar": tid in owned_bpo_ids,
        "icon_url": f"/api/icons/{tid}.png",
        "corp_count": len(corps_list),
        "total_stations": total_stations,
        "highsec_stations": highsec_stations,
        "corps": corps_list,
        "stations": stations,
    }


def search_bpo_npc_sellers(
    *,
    query: str = "",
    type_id: int | None = None,
    market_group_id: int | None = None,
    corp_id: int | None = None,
    hangar_id: int | None = None,
    region_id: int = 10000002,
    origin_system_id: int | None = None,
    highsec_only: bool = False,
    sort_by: str = "price_asc",
    limit: int = 2000,
    station_limit: int = 150,
    _db=None,
) -> dict[str, Any]:
    """按市场分类树、关键词、军团或精确 type_id 查询全宇宙 NPC 官售原图（BPO）及售卖空间站。"""
    conn_mgr = _db or get_db()
    ready = ensure_npc_bpo_trade_data(_db=conn_mgr)
    orig_sys_id, orig_sys_name = resolve_origin_system(region_id, origin_system_id, hangar_id=hangar_id, _db=conn_mgr)
    if not ready:
        return {
            "origin_system_id": orig_sys_id,
            "origin_system_name": orig_sys_name,
            "total": 0,
            "items": [],
            "selected": None,
        }

    owned_bpo_ids = _load_owned_bpo_ids(conn_mgr, hangar_id)
    q = (query or "").strip()
    target_tid = int(type_id) if type_id and int(type_id) > 0 else None

    with conn_mgr.connect("ref") as conn:
        if target_tid is not None:
            exists = conn.execute(
                "SELECT 1 FROM npc_corporation_trade WHERE type_id = ? LIMIT 1",
                (target_tid,),
            ).fetchone()
            if not exists:
                mapped_bpo = _resolve_bpo_from_product(conn_mgr, target_tid)
                if mapped_bpo is not None:
                    target_tid = mapped_bpo

        where_parts = ["i.category_id = 9"]
        params: list[Any] = []

        if market_group_id is not None:
            mg = int(market_group_id)
            if mg == UNCATEGORIZED_MARKET_GROUP_ID:
                if _ref_table_exists(conn, "market_tree"):
                    where_parts.append(
                        "(i.market_group_id IS NULL OR i.market_group_id NOT IN (SELECT market_group_id FROM market_tree))"
                    )
                else:
                    where_parts.append("i.market_group_id IS NULL")
            elif mg > 0:
                desc_mgs = _collect_descendant_market_groups(conn, mg)
                ph_mg = ",".join("?" for _ in desc_mgs)
                where_parts.append(f"i.market_group_id IN ({ph_mg})")
                params.extend(desc_mgs)

        if corp_id is not None and int(corp_id) > 0:
            where_parts.append(
                "EXISTS (SELECT 1 FROM npc_corporation_trade t2 WHERE t2.type_id = i.type_id AND t2.corporation_id = ?)"
            )
            params.append(int(corp_id))

        if q:
            like = f"%{q}%"
            prod_bpo_ids = _find_bpo_ids_by_product_query(conn_mgr, conn, q)
            if prod_bpo_ids:
                ph_pb = ",".join("?" for _ in prod_bpo_ids)
                where_parts.append(
                    f"(i.zh_name LIKE ? OR i.en_name LIKE ? OR CAST(i.type_id AS TEXT) = ? OR i.type_id IN ({ph_pb}))"
                )
                params.extend([like, like, q, *sorted(prod_bpo_ids)])
            else:
                where_parts.append("(i.zh_name LIKE ? OR i.en_name LIKE ? OR CAST(i.type_id AS TEXT) = ?)")
                params.extend([like, like, q])
        elif target_tid is not None and market_group_id is None and (corp_id is None or int(corp_id) <= 0):
            where_parts.append("i.type_id = ?")
            params.append(target_tid)

        where_sql = " AND ".join(where_parts)
        total = int(
            conn.execute(
                f"""
                SELECT COUNT(DISTINCT t.type_id)
                FROM npc_corporation_trade t
                JOIN item i ON i.type_id = t.type_id
                WHERE {where_sql}
                """,
                tuple(params),
            ).fetchone()[0]
        )

        sk = (sort_by or "price_asc").strip().lower()
        if sk == "price_desc":
            order_sql = "base_price DESC, i.type_id ASC"
        elif sk == "name":
            order_sql = "COALESCE(NULLIF(i.zh_name, ''), i.en_name) ASC, i.type_id ASC"
        elif sk == "corp_count":
            order_sql = "corp_count DESC, base_price ASC, i.type_id ASC"
        else:
            order_sql = "CASE WHEN base_price <= 0 THEN 1 ELSE 0 END ASC, base_price ASC, i.type_id ASC"

        rows = conn.execute(
            f"""
            SELECT i.type_id, i.zh_name, i.en_name, COALESCE(i.base_price, 0.0) AS base_price,
                   COUNT(DISTINCT t.corporation_id) AS corp_count, i.market_group_id
            FROM npc_corporation_trade t
            JOIN item i ON i.type_id = t.type_id
            WHERE {where_sql}
            GROUP BY i.type_id
            ORDER BY {order_sql}
            LIMIT ?
            """,
            (*params, max(1, int(limit))),
        ).fetchall()

        items: list[dict[str, Any]] = [
            {
                "type_id": int(r[0]),
                "name": _pick_localized(r[1], r[2], f"Blueprint #{r[0]}"),
                "en_name": str(r[2] or r[1] or f"Blueprint #{r[0]}"),
                "base_price": round(float(r[3] or 0.0), 2),
                "corp_count": int(r[4] or 0),
                "market_group_id": int(r[5]) if r[5] is not None else None,
                "owned_in_hangar": int(r[0]) in owned_bpo_ids,
                "icon_url": f"/api/icons/{int(r[0])}.png",
            }
            for r in rows
        ]

        selected_tid: int | None = (
            target_tid if target_tid is not None else (int(items[0]["type_id"]) if items else None)
        )
        selected = (
            _load_bpo_seller_detail(
                conn,
                selected_tid,
                orig_sys_id,
                highsec_only=highsec_only,
                station_limit=station_limit,
                owned_bpo_ids=owned_bpo_ids,
            )
            if selected_tid is not None
            else None
        )

    return {
        "origin_system_id": orig_sys_id,
        "origin_system_name": orig_sys_name,
        "total": total,
        "items": items,
        "selected": selected,
    }
