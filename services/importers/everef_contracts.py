"""EVE Ref 公开合同快照批量导入器（market.db 可重建缓存）。"""

from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
import tarfile
import tempfile
import time
import urllib.request
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from core.logger import log
from core.sql_utils import chunked, in_placeholders
from services.importers import getcontracts

EVEREF_CONTRACTS_URL = "https://data.everef.net/public-contracts/public-contracts-latest.v2.tar.bz2"
EVEREF_USER_AGENT = "EVE-Online-Industrial-Assistant/1.0 (public-contracts-sync)"
_MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
_DOWNLOAD_CHUNK_BYTES = 1024 * 1024

PUBLIC_CONTRACTS_DDL = """
    CREATE TABLE IF NOT EXISTS public_contracts (
        contract_id INTEGER PRIMARY KEY,
        region_id INTEGER NOT NULL,
        type TEXT NOT NULL,
        title TEXT,
        price REAL DEFAULT 0,
        buyout REAL DEFAULT 0,
        reward REAL DEFAULT 0,
        collateral REAL DEFAULT 0,
        volume REAL DEFAULT 0,
        days_to_complete INTEGER DEFAULT 0,
        issuer_id INTEGER,
        issuer_corporation_id INTEGER,
        date_issued TEXT,
        date_expired TEXT,
        start_location_id INTEGER,
        end_location_id INTEGER,
        for_corporation INTEGER DEFAULT 0,
        fetch_time TEXT NOT NULL,
        items_fetched_at TEXT
    )
"""

CONTRACT_ITEMS_DDL = """
    CREATE TABLE IF NOT EXISTS contract_items (
        contract_id INTEGER NOT NULL,
        record_id INTEGER NOT NULL,
        item_id INTEGER,
        type_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL,
        is_blueprint_copy INTEGER DEFAULT 0,
        is_included INTEGER DEFAULT 1,
        material_efficiency INTEGER DEFAULT 0,
        time_efficiency INTEGER DEFAULT 0,
        runs INTEGER DEFAULT 1,
        PRIMARY KEY (contract_id, record_id)
    )
"""

CONTRACT_BIDS_DDL = """
    CREATE TABLE IF NOT EXISTS contract_bids (
        contract_id INTEGER NOT NULL,
        bid_id INTEGER NOT NULL,
        amount REAL NOT NULL DEFAULT 0,
        date_bid TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (contract_id, bid_id)
    )
"""

CONTRACT_BIDS_INDEX_DDL = "CREATE INDEX IF NOT EXISTS idx_contract_bids_cid ON contract_bids(contract_id)"

CONTRACT_SNAPSHOT_META_DDL = """
    CREATE TABLE IF NOT EXISTS contract_snapshot_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
"""

_TYPES_WITH_ITEMS = frozenset({"item_exchange", "auction"})
_BATCH_SIZE = 5000


def _to_int(val: Any, default: int = 0) -> int:
    """安全将 CSV 字符串转换为整数，空值或非法值返回 default。"""
    if val is None:
        return default
    text = str(val).strip()
    if not text:
        return default
    try:
        return int(text)
    except ValueError:
        try:
            return int(float(text))
        except ValueError:
            return default


def _to_opt_int(val: Any) -> int | None:
    """安全将 CSV 字符串转换为可选整数，空值或非法值返回 None。"""
    if val is None:
        return None
    text = str(val).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            return int(float(text))
        except ValueError:
            return None


def _to_float(val: Any, default: float = 0.0) -> float:
    """安全将 CSV 字符串转换为浮点数，空值或非法值返回 default。"""
    if val is None:
        return default
    text = str(val).strip()
    if not text:
        return default
    try:
        return float(text)
    except ValueError:
        return default


def _to_bool(val: Any, default: bool = False) -> bool:
    """安全将 CSV 字符串转换为布尔值，支持 true/false/1/0。"""
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    text = str(val).strip().lower()
    if not text:
        return default
    if text in {"true", "1", "yes"}:
        return True
    if text in {"false", "0", "no"}:
        return False
    return default


def _ensure_tables(conn: sqlite3.Connection) -> None:
    """确保 market.db 中合同、物品、出价及快照元数据表结构就绪。"""
    cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='public_contracts'")
    if cur.fetchone() is not None:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(public_contracts)").fetchall()}
        if "buyout" not in cols:
            log.info("  合同表为旧结构，重建")
            conn.execute("DROP TABLE IF EXISTS contract_bids")
            conn.execute("DROP TABLE IF EXISTS contract_items")
            conn.execute("DROP TABLE IF EXISTS public_contracts")

    conn.execute(PUBLIC_CONTRACTS_DDL)
    conn.execute(CONTRACT_ITEMS_DDL)
    conn.execute(CONTRACT_BIDS_DDL)
    conn.execute(CONTRACT_SNAPSHOT_META_DDL)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_contracts_region ON public_contracts(region_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_contracts_type ON public_contracts(type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_contracts_expired ON public_contracts(date_expired)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_contracts_region_type_exp ON public_contracts(region_id, type, date_expired)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_contracts_fetched ON public_contracts(items_fetched_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_items_type ON contract_items(type_id)")
    conn.execute(CONTRACT_BIDS_INDEX_DDL)


def _head_remote_headers(url: str, *, timeout: float = 15.0) -> tuple[str, str]:
    """发送 HEAD 请求获取远程 Last-Modified 与 ETag。"""
    from core.outbound_http import OutboundPolicy, open_url

    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": EVEREF_USER_AGENT})
    with open_url(req, policy=OutboundPolicy.TRUSTED_API, timeout=timeout, max_retries=0) as resp:
        last_modified = str(resp.headers.get("Last-Modified") or "").strip()
        etag = str(resp.headers.get("ETag") or "").strip()
    return last_modified, etag


def _download_archive_to_temp(
    url: str,
    *,
    timeout: float = 60.0,
    max_bytes: int = _MAX_ARCHIVE_BYTES,
) -> tuple[str, str, str]:
    """流式下载 tar.bz2 归档至临时文件并限制大小，返回 (临时文件路径, Last-Modified, ETag)。"""
    req = urllib.request.Request(url, headers={"User-Agent": EVEREF_USER_AGENT})
    tmp_path = ""
    total = 0
    try:
        with tempfile.NamedTemporaryFile(prefix="everef_contracts_", suffix=".tar.bz2", delete=False) as tmp:
            tmp_path = tmp.name
            from core.outbound_http import OutboundPolicy, open_url

            with open_url(req, policy=OutboundPolicy.TRUSTED_API, timeout=timeout, max_retries=1) as resp:
                last_modified = str(resp.headers.get("Last-Modified") or "").strip()
                etag = str(resp.headers.get("ETag") or "").strip()
                content_len = str(resp.headers.get("Content-Length") or "").strip()
                if content_len.isdigit() and int(content_len) > max_bytes:
                    raise ValueError(f"EVE Ref 合同快照超出大小上限: {content_len} > {max_bytes}")
                while True:
                    chunk = resp.read(_DOWNLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"EVE Ref 合同快照下载超出大小上限: {total} > {max_bytes}")
                    tmp.write(chunk)
        return tmp_path, last_modified, etag
    except Exception:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def _find_member(tar: tarfile.TarFile, filename: str) -> tarfile.TarInfo | None:
    """按文件名后缀定位 tar 包中的成员。"""
    suffix = f"/{filename}"
    for member in tar.getmembers():
        if not member.isfile():
            continue
        name = member.name.replace("\\", "/")
        if name == filename or name.endswith(suffix):
            return member
    return None


def _parse_contracts_csv(
    tar: tarfile.TarFile,
    target_regions: set[int] | None,
    scrape_end: str,
) -> tuple[list[tuple[Any, ...]], set[int]]:
    """解析 contracts.csv 并按星域集合过滤，返回入库行与匹配的 contract_id 集合。"""
    member = _find_member(tar, "contracts.csv")
    if member is None:
        return [], set()
    raw_file = tar.extractfile(member)
    if raw_file is None:
        return [], set()

    rows: list[tuple[Any, ...]] = []
    contract_ids: set[int] = set()
    text_stream = io.TextIOWrapper(raw_file, encoding="utf-8", errors="replace", newline="")
    reader = csv.DictReader(text_stream)
    for rec in reader:
        rid = _to_int(rec.get("region_id"), 0)
        if target_regions and rid not in target_regions:
            continue
        cid = _to_int(rec.get("contract_id"), 0)
        if cid <= 0:
            continue
        ctype = str(rec.get("type") or "").strip()
        items_fetched_at = scrape_end if ctype in _TYPES_WITH_ITEMS else None
        contract_ids.add(cid)
        rows.append(
            (
                cid,
                rid,
                ctype,
                str(rec.get("title") or ""),
                _to_float(rec.get("price"), 0.0),
                _to_float(rec.get("buyout"), 0.0),
                _to_float(rec.get("reward"), 0.0),
                _to_float(rec.get("collateral"), 0.0),
                _to_float(rec.get("volume"), 0.0),
                _to_int(rec.get("days_to_complete"), 0),
                _to_opt_int(rec.get("issuer_id")),
                _to_opt_int(rec.get("issuer_corporation_id")),
                str(rec.get("date_issued") or ""),
                str(rec.get("date_expired") or ""),
                _to_opt_int(rec.get("start_location_id")),
                _to_opt_int(rec.get("end_location_id")),
                1 if _to_bool(rec.get("for_corporation"), False) else 0,
                scrape_end,
                items_fetched_at,
            )
        )
    return rows, contract_ids


def _parse_items_csv(tar: tarfile.TarFile, contract_ids: set[int]) -> list[tuple[Any, ...]]:
    """解析 contract_items.csv，仅保留 contract_ids 中存在的合同物品。"""
    if not contract_ids:
        return []
    member = _find_member(tar, "contract_items.csv")
    if member is None:
        return []
    raw_file = tar.extractfile(member)
    if raw_file is None:
        return []

    rows: list[tuple[Any, ...]] = []
    text_stream = io.TextIOWrapper(raw_file, encoding="utf-8", errors="replace", newline="")
    reader = csv.DictReader(text_stream)
    for rec in reader:
        cid = _to_int(rec.get("contract_id"), 0)
        if cid not in contract_ids:
            continue
        type_id = _to_int(rec.get("type_id"), 0)
        if type_id <= 0:
            continue
        rows.append(
            (
                cid,
                _to_int(rec.get("record_id"), 0),
                _to_opt_int(rec.get("item_id")),
                type_id,
                _to_int(rec.get("quantity"), 0),
                1 if _to_bool(rec.get("is_blueprint_copy"), False) else 0,
                1 if _to_bool(rec.get("is_included"), True) else 0,
                _to_int(rec.get("material_efficiency"), 0),
                _to_int(rec.get("time_efficiency"), 0),
                _to_int(rec.get("runs"), 1),
            )
        )
    return rows


def _parse_bids_csv(tar: tarfile.TarFile, contract_ids: set[int]) -> list[tuple[Any, ...]]:
    """解析 contract_bids.csv，仅保留 contract_ids 中存在的合同出价。"""
    if not contract_ids:
        return []
    member = _find_member(tar, "contract_bids.csv")
    if member is None:
        return []
    raw_file = tar.extractfile(member)
    if raw_file is None:
        return []

    rows: list[tuple[Any, ...]] = []
    text_stream = io.TextIOWrapper(raw_file, encoding="utf-8", errors="replace", newline="")
    reader = csv.DictReader(text_stream)
    for rec in reader:
        cid = _to_int(rec.get("contract_id"), 0)
        if cid not in contract_ids:
            continue
        bid_id = _to_int(rec.get("bid_id"), 0)
        if bid_id <= 0:
            continue
        rows.append(
            (
                cid,
                bid_id,
                _to_float(rec.get("amount"), 0.0),
                str(rec.get("date_bid") or ""),
            )
        )
    return rows


def _executemany_batched(conn: sqlite3.Connection, sql: str, rows: list[tuple[Any, ...]]) -> None:
    """按固定批次执行 executemany，避免单批过大。"""
    for start in range(0, len(rows), _BATCH_SIZE):
        conn.executemany(sql, rows[start : start + _BATCH_SIZE])


def sync_everef_contracts(
    region_ids: list[int] | None = None,
    *,
    force: bool = False,
    progress_cb: Callable[[int, int, str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """从 EVE Ref 公开合同快照批量导入 market.db。

    Args:
        region_ids: 可选的目标星域 ID 列表；为 None 或空时全服导入。
        force: 为 True 时忽略远程 Last-Modified/ETag 比对，强制重导。
        progress_cb: 可选进度回调 `(done, total, message)`。
        should_stop: 可选停止探测回调，返回 True 时中止导入。

    Returns:
        包含 `ok`、`source`、`skipped`、`scrape_end`、`contracts_count`、
        `items_count`、`bids_count`、`elapsed_ms` 的结果字典。
    """
    t0 = time.perf_counter()
    db_path = getcontracts._db_path()
    target_regions = {int(r) for r in region_ids if int(r) > 0} if region_ids else None

    if should_stop is not None and should_stop():
        return {
            "ok": False,
            "source": "everef",
            "skipped": True,
            "scrape_end": "",
            "contracts_count": 0,
            "items_count": 0,
            "bids_count": 0,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    with closing(sqlite3.connect(db_path, timeout=30)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA busy_timeout=30000")
        _ensure_tables(conn)
        meta = dict(conn.execute("SELECT key, value FROM contract_snapshot_meta").fetchall())
        has_rows = conn.execute("SELECT 1 FROM public_contracts LIMIT 1").fetchone() is not None
        conn.commit()

    if not force and has_rows:
        try:
            remote_lm, remote_etag = _head_remote_headers(EVEREF_CONTRACTS_URL)
        except Exception as exc:  # 外部网络异常时继续走下载流程
            log.warning("EVE Ref 合同快照 HEAD 检查失败，尝试直接下载: %s", exc)
        else:
            local_lm = meta.get("last_modified", "")
            local_etag = meta.get("etag", "")
            matched = (remote_etag and remote_etag == local_etag) or (remote_lm and remote_lm == local_lm)
            if matched:
                if progress_cb is not None:
                    progress_cb(1, 1, "EVE Ref 快照未更新，跳过导入")
                return {
                    "ok": True,
                    "source": "everef",
                    "skipped": True,
                    "scrape_end": meta.get("scrape_end", ""),
                    "contracts_count": 0,
                    "items_count": 0,
                    "bids_count": 0,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
                }

    if progress_cb is not None:
        progress_cb(0, 4, "正在下载 EVE Ref 公开合同快照...")
    tmp_path, last_modified, etag = _download_archive_to_temp(EVEREF_CONTRACTS_URL, timeout=60.0)
    try:
        if should_stop is not None and should_stop():
            return {
                "ok": False,
                "source": "everef",
                "skipped": True,
                "scrape_end": "",
                "contracts_count": 0,
                "items_count": 0,
                "bids_count": 0,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
            }

        if progress_cb is not None:
            progress_cb(1, 4, "正在解压并解析快照...")

        with tarfile.open(name=tmp_path, mode="r:bz2") as tar:
            scrape_end = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            meta_member = _find_member(tar, "meta.json")
            if meta_member is not None:
                meta_file = tar.extractfile(meta_member)
                if meta_file is not None:
                    parsed_meta = json.loads(meta_file.read().decode("utf-8", errors="replace"))
                    if isinstance(parsed_meta, dict) and parsed_meta.get("scrape_end"):
                        scrape_end = str(parsed_meta["scrape_end"]).strip()

            contract_rows, contract_ids = _parse_contracts_csv(tar, target_regions, scrape_end)
            if not contract_rows:
                log.warning("EVE Ref 合同快照解析结果为空，中止导入且不清空旧表")
                return {
                    "ok": False,
                    "source": "everef",
                    "skipped": True,
                    "scrape_end": scrape_end,
                    "contracts_count": 0,
                    "items_count": 0,
                    "bids_count": 0,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
                }
            if progress_cb is not None:
                progress_cb(2, 4, f"已解析合同 {len(contract_rows)} 条，正在解析物品与出价...")

            item_rows = _parse_items_csv(tar, contract_ids)
            bid_rows = _parse_bids_csv(tar, contract_ids)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    if should_stop is not None and should_stop():
        return {
            "ok": False,
            "source": "everef",
            "skipped": True,
            "scrape_end": scrape_end,
            "contracts_count": 0,
            "items_count": 0,
            "bids_count": 0,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    if progress_cb is not None:
        progress_cb(3, 4, "正在批量写入 market.db...")

    imported_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with closing(sqlite3.connect(db_path, timeout=30)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA busy_timeout=30000")
        _ensure_tables(conn)

        conn.execute("BEGIN")
        try:
            for cid_chunk in chunked(sorted(contract_ids), 500):
                ph = in_placeholders(len(cid_chunk))
                conn.execute(f"DELETE FROM contract_items WHERE contract_id IN ({ph})", tuple(cid_chunk))
                conn.execute(f"DELETE FROM contract_bids WHERE contract_id IN ({ph})", tuple(cid_chunk))

            _executemany_batched(
                conn,
                """
                INSERT INTO public_contracts
                (contract_id, region_id, type, title, price, buyout, reward, collateral,
                 volume, days_to_complete, issuer_id, issuer_corporation_id,
                 date_issued, date_expired, start_location_id, end_location_id,
                 for_corporation, fetch_time, items_fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(contract_id) DO UPDATE SET
                    region_id = excluded.region_id,
                    type = excluded.type,
                    title = excluded.title,
                    price = excluded.price,
                    buyout = excluded.buyout,
                    reward = excluded.reward,
                    collateral = excluded.collateral,
                    volume = excluded.volume,
                    days_to_complete = excluded.days_to_complete,
                    issuer_id = excluded.issuer_id,
                    issuer_corporation_id = excluded.issuer_corporation_id,
                    date_issued = excluded.date_issued,
                    date_expired = excluded.date_expired,
                    start_location_id = excluded.start_location_id,
                    end_location_id = excluded.end_location_id,
                    for_corporation = excluded.for_corporation,
                    fetch_time = excluded.fetch_time,
                    items_fetched_at = excluded.items_fetched_at
                """,
                contract_rows,
            )

            _executemany_batched(
                conn,
                """
                INSERT OR REPLACE INTO contract_items
                (contract_id, record_id, item_id, type_id, quantity, is_blueprint_copy,
                 is_included, material_efficiency, time_efficiency, runs)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                item_rows,
            )

            _executemany_batched(
                conn,
                """
                INSERT OR REPLACE INTO contract_bids
                (contract_id, bid_id, amount, date_bid)
                VALUES (?, ?, ?, ?)
                """,
                bid_rows,
            )

            if target_regions:
                rids = sorted(target_regions)
                ph = ",".join("?" * len(rids))
                params = (*rids, scrape_end)
                conn.execute(
                    f"""
                    DELETE FROM contract_items WHERE contract_id IN (
                        SELECT contract_id FROM public_contracts
                        WHERE region_id IN ({ph}) AND fetch_time <> ?
                    )
                    """,
                    params,
                )
                conn.execute(
                    f"""
                    DELETE FROM contract_bids WHERE contract_id IN (
                        SELECT contract_id FROM public_contracts
                        WHERE region_id IN ({ph}) AND fetch_time <> ?
                    )
                    """,
                    params,
                )
                conn.execute(
                    f"DELETE FROM public_contracts WHERE region_id IN ({ph}) AND fetch_time <> ?",
                    params,
                )
            else:
                conn.execute(
                    """
                    DELETE FROM contract_items WHERE contract_id IN (
                        SELECT contract_id FROM public_contracts WHERE fetch_time <> ?
                    )
                    """,
                    (scrape_end,),
                )
                conn.execute(
                    """
                    DELETE FROM contract_bids WHERE contract_id IN (
                        SELECT contract_id FROM public_contracts WHERE fetch_time <> ?
                    )
                    """,
                    (scrape_end,),
                )
                conn.execute("DELETE FROM public_contracts WHERE fetch_time <> ?", (scrape_end,))

            conn.executemany(
                "INSERT OR REPLACE INTO contract_snapshot_meta (key, value) VALUES (?, ?)",
                [
                    ("last_modified", last_modified),
                    ("etag", etag),
                    ("scrape_end", scrape_end),
                    ("imported_at", imported_at),
                ],
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    if progress_cb is not None:
        progress_cb(
            4,
            4,
            f"EVE Ref 导入完成：合同 {len(contract_rows)}，物品 {len(item_rows)}，出价 {len(bid_rows)}",
        )
    log.info(
        "  EVE Ref 合同快照导入完成: contracts=%d, items=%d, bids=%d, scrape_end=%s, elapsed=%.1fms",
        len(contract_rows),
        len(item_rows),
        len(bid_rows),
        scrape_end,
        elapsed_ms,
    )
    return {
        "ok": True,
        "source": "everef",
        "skipped": False,
        "scrape_end": scrape_end,
        "contracts_count": len(contract_rows),
        "items_count": len(item_rows),
        "bids_count": len(bid_rows),
        "elapsed_ms": elapsed_ms,
    }


__all__ = [
    "CONTRACT_BIDS_DDL",
    "CONTRACT_BIDS_INDEX_DDL",
    "CONTRACT_SNAPSHOT_META_DDL",
    "EVEREF_CONTRACTS_URL",
    "sync_everef_contracts",
]
