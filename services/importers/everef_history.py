"""EVE Ref 每日市场历史归档批量导入器（market.db 可重建缓存）。

数据源:
  https://data.everef.net/market-history/{YYYY}/market-history-{YYYY-MM-DD}.csv.bz2

表 `history_archive_meta` 位于 `market.db`，属于可重建缓存，不走 `schema_migrations`。
"""

from __future__ import annotations

import bz2
import csv
import io
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from services.infra.database_manager import get_db

EVEREF_HISTORY_URL = "https://data.everef.net/market-history/{year}/market-history-{date_str}.csv.bz2"
EVEREF_USER_AGENT = "EVE-Online-Industrial-Assistant/1.0 (history-archive-sync)"
DEFAULT_REGION_ID = 10000002  # The Forge (Jita)
DEFAULT_TRADE_HUB_REGION_IDS: tuple[int, ...] = (10000002, 10000043, 10000032, 10000030, 10000042)
SQLITE_HISTORY_KEEP_DAYS = 35
_MAX_ARCHIVE_BYTES = 200 * 1024 * 1024
_MAX_DECOMPRESSED_BYTES = 512 * 1024 * 1024
_DOWNLOAD_CHUNK_BYTES = 1024 * 1024
_DECOMPRESS_CHUNK_BYTES = 256 * 1024

HISTORY_ARCHIVE_META_DDL = """
    CREATE TABLE IF NOT EXISTS history_archive_meta (
        date TEXT NOT NULL,
        region_id INTEGER NOT NULL,
        fetched_at TEXT NOT NULL,
        PRIMARY KEY (date, region_id)
    )
"""


def _ensure_tables(conn) -> None:
    from services.market.price_history_ddl import PRICE_HISTORY_DDL, PRICE_HISTORY_INDEX_DDL

    conn.execute(PRICE_HISTORY_DDL)
    conn.execute(PRICE_HISTORY_INDEX_DDL)
    conn.execute(HISTORY_ARCHIVE_META_DDL)


def _decompress_bz2_bounded(bz2_bytes: bytes, *, max_bytes: int = _MAX_DECOMPRESSED_BYTES) -> bytes:
    """使用 `bz2.BZ2Decompressor` 分块解压并强制执行输出字节上限，防止压缩炸弹。"""
    decompressor = bz2.BZ2Decompressor()
    chunks: list[bytes] = []
    total = 0
    view = memoryview(bz2_bytes)
    offset = 0
    while offset < len(view) and not decompressor.eof:
        chunk = bytes(view[offset : offset + _DECOMPRESS_CHUNK_BYTES])
        offset += len(chunk)
        pending = chunk
        while not decompressor.eof:
            remaining = max_bytes - total
            out = decompressor.decompress(pending, max_length=min(_DECOMPRESS_CHUNK_BYTES, max(1, remaining + 1)))
            total += len(out)
            if total > max_bytes:
                raise ValueError(f"EVE Ref 历史归档解压超出上限: {total} > {max_bytes} bytes")
            if out:
                chunks.append(out)
            if decompressor.needs_input:
                break
            pending = b""
    if not decompressor.eof:
        raise ValueError("EVE Ref 历史归档 bz2 数据不完整或已截断")
    return b"".join(chunks)


def parse_everef_csv_bytes(
    bz2_bytes: bytes,
    target_regions: set[int],
    *,
    max_decompressed_bytes: int = _MAX_DECOMPRESSED_BYTES,
) -> list[tuple[int, int, str, float, float, float, int, int]]:
    """解压 EVE Ref `.csv.bz2`（带流式字节上限保护）并按 `target_regions` 过滤。

    返回 `(type_id, region_id, date, average, highest, lowest, volume, order_count)` 列表。
    """
    if not bz2_bytes or not target_regions:
        return []
    raw_text = _decompress_bz2_bounded(bz2_bytes, max_bytes=max_decompressed_bytes).decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(raw_text))
    rows: list[tuple[int, int, str, float, float, float, int, int]] = []
    for rec in reader:
        try:
            rid = int(rec["region_id"])
            if rid not in target_regions:
                continue
            tid = int(rec["type_id"])
            day = str(rec["date"]).strip()[:10]
            avg = float(rec.get("average") or 0.0)
            high = float(rec.get("highest") or avg)
            low = float(rec.get("lowest") or avg)
            vol = int(float(rec.get("volume") or 0))
            oc = int(float(rec.get("order_count") or 0))
        except (KeyError, TypeError, ValueError):
            continue
        if tid <= 0 or not day:
            continue
        rows.append((tid, rid, day, avg, high, low, vol, oc))
    return rows


def _download_archive(
    url: str,
    *,
    timeout: float = 30.0,
    max_bytes: int = _MAX_ARCHIVE_BYTES,
) -> bytes | None:
    """下载单个 `.csv.bz2` 归档（强制 Content-Length 与流式字节上限）；404 返回 None。"""
    from core.outbound_http import OutboundPolicy, open_url

    req = urllib.request.Request(url, headers={"User-Agent": EVEREF_USER_AGENT})
    try:
        with open_url(req, policy=OutboundPolicy.TRUSTED_API, timeout=timeout, max_retries=1) as resp:
            content_len = str(resp.headers.get("Content-Length") or "").strip()
            if content_len.isdigit() and int(content_len) > max_bytes:
                raise ValueError(f"EVE Ref 历史归档超出下载大小上限: {content_len} > {max_bytes}")
            buf = bytearray()
            while True:
                chunk = resp.read(_DOWNLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                if len(buf) + len(chunk) > max_bytes:
                    raise ValueError(f"EVE Ref 历史归档下载超出大小上限: > {max_bytes}")
                buf.extend(chunk)
            return bytes(buf)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def sync_everef_history(
    region_ids: list[int] | None = None,
    days: int = 90,
    progress_cb: Callable[[int, int, str], None] | None = None,
    _db=None,
    should_stop: Callable[[], bool] | None = None,
    max_consecutive_errors: int = 3,
) -> dict[str, Any]:
    """从 EVE Ref 每日归档回填 `market.db.price_history`。

    跳过 `history_archive_meta` 中已记录的 `(date, region_id)`。
    支持 `should_stop` 实时取消与连续下载失败熔断（默认连续 3 天失败即早退）。
    返回 `{"days_imported": int, "rows_written": int, "days_skipped": int, "errors": list[str], "cancelled": bool}`。
    """
    targets = sorted({int(r) for r in (region_ids or [DEFAULT_REGION_ID]) if int(r) > 0})
    window = max(1, int(days))
    if not targets:
        return {"days_imported": 0, "rows_written": 0, "days_skipped": 0, "errors": [], "cancelled": False}

    today = datetime.now(UTC).date()
    date_list = [(today - timedelta(days=offset)).isoformat() for offset in range(window - 1, -1, -1)]
    total = len(date_list)

    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt") as conn:
        _ensure_tables(conn)
        ph = ",".join("?" * len(targets))
        existing_meta: set[tuple[str, int]] = {
            (str(d), int(rid))
            for d, rid in conn.execute(
                f"SELECT date, region_id FROM history_archive_meta WHERE region_id IN ({ph})",
                targets,
            ).fetchall()
        }

    days_imported = 0
    rows_written = 0
    days_skipped = 0
    errors: list[str] = []
    consecutive_errors = 0
    cancelled = False

    for idx, day_str in enumerate(date_list, start=1):
        if should_stop is not None and should_stop():
            cancelled = True
            break
        missing_regions = {rid for rid in targets if (day_str, rid) not in existing_meta}
        if not missing_regions:
            days_skipped += 1
            if progress_cb is not None:
                progress_cb(idx, total, day_str)
            continue

        year = day_str[:4]
        url = EVEREF_HISTORY_URL.format(year=year, date_str=day_str)
        try:
            payload = _download_archive(url)
        except Exception as exc:
            errors.append(f"{day_str}: {exc}")
            consecutive_errors += 1
            if progress_cb is not None:
                progress_cb(idx, total, day_str)
            if max_consecutive_errors > 0 and consecutive_errors >= max_consecutive_errors:
                errors.append(f"连续 {consecutive_errors} 天下载失败，已熔断中止剩余日期")
                break
            continue

        consecutive_errors = 0
        if payload is None:
            # 404（当日或归档尚未发布）静默跳过
            days_skipped += 1
            if progress_cb is not None:
                progress_cb(idx, total, day_str)
            continue

        try:
            parsed = parse_everef_csv_bytes(payload, missing_regions)
        except Exception as exc:
            errors.append(f"{day_str} parse error: {exc}")
            if progress_cb is not None:
                progress_cb(idx, total, day_str)
            continue

        now_iso = datetime.now(UTC).isoformat()
        with conn_mgr.connect("mkt") as conn:
            _ensure_tables(conn)
            if parsed:
                conn.executemany(
                    """INSERT OR REPLACE INTO price_history
                       (type_id, region_id, date, average, highest, lowest, volume, order_count, fetched_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    [(*row, now_iso) for row in parsed],
                )
                conn.executemany(
                    "INSERT OR REPLACE INTO history_archive_meta (date, region_id, fetched_at) VALUES (?, ?, ?)",
                    [(day_str, rid, now_iso) for rid in sorted(missing_regions)],
                )
            conn.commit()

        days_imported += 1
        rows_written += len(parsed)
        if progress_cb is not None:
            progress_cb(idx, total, day_str)

    if rows_written > 0:
        keep_window = SQLITE_HISTORY_KEEP_DAYS
        cutoff_str = (datetime.now(UTC).date() - timedelta(days=keep_window)).isoformat()
        try:
            with conn_mgr.connect("mkt") as conn:
                conn.execute("DELETE FROM price_history WHERE date < ?", (cutoff_str,))
                conn.commit()
        except Exception:
            from core.logger import log

            log.debug("EVE Ref 回填后裁剪过期 price_history 失败", exc_info=True)

    return {
        "days_imported": days_imported,
        "rows_written": rows_written,
        "days_skipped": days_skipped,
        "errors": errors,
        "cancelled": cancelled,
    }


__all__ = [
    "EVEREF_HISTORY_URL",
    "HISTORY_ARCHIVE_META_DDL",
    "parse_everef_csv_bytes",
    "sync_everef_history",
]
