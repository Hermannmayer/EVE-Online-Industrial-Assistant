"""ESI 钱包交易（from_id 游标分页）与流水（page 分页）增量归档服务。"""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from core.container import get_container
from core.logger import log
from domain.financial_ledger import classify_journal_expense
from services.esi import esi_oauth_resources as _rs
from services.esi import esi_oauth_scopes as _sc
from services.esi import esi_oauth_tokens as _tk
from services.infra.schema_migrations_financial_ledger import FINANCIAL_LEDGER_DDL_STATEMENTS

_MAX_TX_PAGES = 20


def _is_npc_corporation(corp_id: int) -> bool:
    cid = int(corp_id or 0)
    return 1_000_000 <= cid < 2_000_000


def ensure_financial_ledger_tables(conn: Any | None = None) -> None:
    """幂等确保财务账本 3 张归档表存在（兼容尚未重启迁移的单测库）。"""
    if conn is not None:
        for stmt in FINANCIAL_LEDGER_DDL_STATEMENTS:
            conn.execute(stmt)
        return
    with get_container().db.connect("user") as c:
        for stmt in FINANCIAL_LEDGER_DDL_STATEMENTS:
            c.execute(stmt)
        c.commit()


async def _fetch_transactions_cursor_async(
    session: aiohttp.ClientSession,
    url: str,
    access_token: str,
    *,
    required_scope: str,
    required_role: str = "",
    label: str,
    granted_scopes: set[str],
    max_pages: int = _MAX_TX_PAGES,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """使用 ESI `?from_id=<最小 transaction_id>` 倒序游标分页拉取钱包交易明细。"""
    from services.esi.client import GLOBAL_ESI_LIMITER

    headers = {"Authorization": f"Bearer {access_token}"}
    seen_ids: set[int] = set()
    collected: list[dict[str, Any]] = []
    from_id: int | None = None

    for _page in range(max_pages):
        page_url = f"{url}?from_id={from_id}" if from_id is not None else url
        status = 0
        body = ""
        page_items: list[dict[str, Any]] = []
        for attempt in range(3):
            try:
                await GLOBAL_ESI_LIMITER.acquire()
                async with session.get(page_url, headers=headers) as resp:
                    status = resp.status
                    if status == 200:
                        data = await resp.json(content_type=None)
                        page_items = [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
                        break
                    if status in (401, 403):
                        body = await resp.text()
                        break
                    if status in (420, 429, 500, 502, 503, 504) and attempt < 2:
                        await asyncio.sleep(min(2**attempt, 4))
                        continue
                    body = await resp.text()
                    break
            except (TimeoutError, aiohttp.ClientError) as exc:
                if attempt >= 2:
                    return collected, {"ok": False, "error_code": "network_error", "error": str(exc)}
                await asyncio.sleep(min(2**attempt, 4))

        if status == 401:
            return collected, {"ok": False, "error_code": "auth_revoked", "status": 401, "error": "ESI 授权已失效"}
        if status == 403:
            code, msg = _sc._format_403_error(
                required_scope=required_scope,
                required_role=required_role,
                granted_scopes=granted_scopes,
                label=label,
            )
            return collected, {"ok": False, "error_code": code, "status": 403, "error": msg}
        if status != 200:
            return collected, {
                "ok": False,
                "error_code": "esi_error",
                "status": status,
                "error": f"拉取{label}失败（HTTP {status}）: {body[:160]}",
            }
        if not page_items:
            break

        new_count = 0
        min_id: int | None = None
        for row in page_items:
            tid = int(row.get("transaction_id") or 0)
            if tid <= 0:
                continue
            if min_id is None or tid < min_id:
                min_id = tid
            if tid not in seen_ids:
                seen_ids.add(tid)
                collected.append(row)
                new_count += 1

        if new_count == 0 or min_id is None or (from_id is not None and min_id >= from_id):
            break
        from_id = min_id
        if len(page_items) < 2500:
            break

    return collected, None


def _persist_archive_rows(
    *,
    tx_rows: list[tuple[Any, ...]],
    journal_rows: list[tuple[Any, ...]],
    lot_rows: list[tuple[Any, ...]],
    owned_entity_ids: set[int],
) -> dict[str, int]:
    """幂等写入归档交易、流水、成本批次并更新内部互转标记。"""
    db = get_container().db
    with db.connect("user") as conn:
        ensure_financial_ledger_tables(conn)
        tx_before = int(conn.execute("SELECT COUNT(*) FROM wallet_transactions_archive").fetchone()[0] or 0)
        j_before = int(conn.execute("SELECT COUNT(*) FROM wallet_journal_archive").fetchone()[0] or 0)
        l_before = int(conn.execute("SELECT COUNT(*) FROM cost_lot_entries").fetchone()[0] or 0)

        if tx_rows:
            conn.executemany(
                """
                INSERT OR IGNORE INTO wallet_transactions_archive (
                    owner_type, owner_id, division, transaction_id, date_iso,
                    type_id, quantity, unit_price, is_buy, location_id,
                    client_id, journal_ref_id, is_internal_transfer, is_ignored
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                tx_rows,
            )
        if journal_rows:
            conn.executemany(
                """
                INSERT OR IGNORE INTO wallet_journal_archive (
                    owner_type, owner_id, division, journal_id, date_iso,
                    ref_type, amount, balance, first_party_id, second_party_id,
                    context_id, context_id_type, expense_category, is_internal_transfer, is_ignored
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                journal_rows,
            )
        if lot_rows:
            conn.executemany(
                """
                INSERT OR IGNORE INTO cost_lot_entries (
                    owner_type, owner_id, type_id, quantity, unit_cost,
                    manual_unit_cost, source_kind, source_ref_id,
                    included_job_tax, cost_basis, is_ignored, occurred_at
                ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, 0, 'actual', 0, ?)
                """,
                lot_rows,
            )

        if owned_entity_ids:
            ph = ",".join("?" for _ in owned_entity_ids)
            ids_tuple = tuple(sorted(owned_entity_ids))
            conn.execute(
                f"UPDATE wallet_transactions_archive SET is_internal_transfer = 1 WHERE client_id IN ({ph})",
                ids_tuple,
            )
            conn.execute(
                f"UPDATE wallet_journal_archive SET is_internal_transfer = 1 "
                f"WHERE (first_party_id IN ({ph}) AND second_party_id IN ({ph})) "
                f"OR ref_type = 'corporation_account_withdrawal'",
                ids_tuple + ids_tuple,
            )

        conn.commit()
        tx_after = int(conn.execute("SELECT COUNT(*) FROM wallet_transactions_archive").fetchone()[0] or 0)
        j_after = int(conn.execute("SELECT COUNT(*) FROM wallet_journal_archive").fetchone()[0] or 0)
        l_after = int(conn.execute("SELECT COUNT(*) FROM cost_lot_entries").fetchone()[0] or 0)

    return {
        "transactions_added": max(0, tx_after - tx_before),
        "journals_added": max(0, j_after - j_before),
        "lots_added": max(0, l_after - l_before),
    }


async def _sync_wallet_archive_async(*, include_corp: bool = True) -> dict[str, Any]:
    rows = _tk.list_token_rows()
    if not rows:
        return {
            "ok": False,
            "error": "尚未绑定任何 ESI 角色",
            "transactions_added": 0,
            "journals_added": 0,
            "lots_added": 0,
            "corp_warnings": [],
            "missing_corp_wallet_scope": False,
        }

    base = _sc.ESI_BASE
    owned_ids: set[int] = {int(r["character_id"]) for r in rows if int(r.get("character_id") or 0) > 0}
    tx_rows: list[tuple[Any, ...]] = []
    journal_rows: list[tuple[Any, ...]] = []
    lot_rows: list[tuple[Any, ...]] = []
    corp_seen: set[int] = set()
    corp_pending_warnings: dict[int, list[str]] = {}
    corp_missing_scope_ids: set[int] = set()
    char_errors: list[str] = []

    async with aiohttp.ClientSession(trust_env=True, timeout=_sc._TIMEOUT) as session:
        for trow in rows:
            cid = int(trow.get("character_id") or 0)
            if cid <= 0:
                continue
            name = str(trow.get("character_name") or cid)
            try:
                access_token, cid, name = await _tk.get_valid_access_token(cid)
            except Exception as exc:
                char_errors.append(f"{name}: {exc}")
                continue
            granted = _tk._extract_granted_scopes(access_token)

            c_tx, c_tx_err = await _fetch_transactions_cursor_async(
                session,
                f"{base}/characters/{cid}/wallet/transactions/",
                access_token,
                required_scope="esi-wallet.read_character_wallet.v1",
                label=f"{name} 钱包交易",
                granted_scopes=granted,
            )
            if c_tx_err:
                char_errors.append(str(c_tx_err.get("error") or ""))
            for r in c_tx:
                tid = int(r.get("type_id") or 0)
                qty = int(r.get("quantity") or 0)
                px = float(r.get("unit_price") or 0.0)
                is_buy = 1 if r.get("is_buy") else 0
                client_id = int(r.get("client_id") or 0)
                date_iso = str(r.get("date") or "")
                tx_id = int(r.get("transaction_id") or 0)
                tx_rows.append(
                    (
                        "character",
                        cid,
                        1,
                        tx_id,
                        date_iso,
                        tid,
                        qty,
                        px,
                        is_buy,
                        int(r.get("location_id") or 0),
                        client_id,
                        int(r.get("journal_ref_id") or 0),
                        0,
                    )
                )
                if is_buy and tid > 0 and qty > 0:
                    lot_rows.append(("character", cid, tid, float(qty), px, "market_buy", tx_id, date_iso))

            c_j, c_j_err = await _rs._get_paged_json_async(
                session,
                f"{base}/characters/{cid}/wallet/journal/",
                access_token,
                required_scope="esi-wallet.read_character_wallet.v1",
                label=f"{name} 钱包流水",
                granted_scopes=granted,
            )
            if c_j_err:
                char_errors.append(str(c_j_err.get("error") or ""))
            for r in c_j:
                rt = str(r.get("ref_type") or "")
                journal_rows.append(
                    (
                        "character",
                        cid,
                        1,
                        int(r.get("id") or 0),
                        str(r.get("date") or ""),
                        rt,
                        float(r.get("amount") or 0.0),
                        float(r["balance"]) if r.get("balance") is not None else None,
                        int(r.get("first_party_id") or 0),
                        int(r.get("second_party_id") or 0),
                        int(r.get("context_id") or 0),
                        str(r.get("context_id_type") or ""),
                        classify_journal_expense(rt),
                        0,
                    )
                )

            if not include_corp:
                continue
            corp_id = await _rs._fetch_character_corp_id_async(session, cid)
            if corp_id <= 0 or _is_npc_corporation(corp_id) or corp_id in corp_seen:
                continue
            owned_ids.add(corp_id)
            if _sc.CORP_WALLET_SCOPE not in granted:
                corp_missing_scope_ids.add(corp_id)
                corp_pending_warnings.setdefault(corp_id, []).append(
                    f"{name} 缺少 {_sc.CORP_WALLET_SCOPE}，已跳过军团 {corp_id} 钱包归档"
                )
                continue

            corp_ok_any = False
            for div in range(1, 8):
                d_tx, d_tx_err = await _fetch_transactions_cursor_async(
                    session,
                    f"{base}/corporations/{corp_id}/wallets/{div}/transactions/",
                    access_token,
                    required_scope=_sc.CORP_WALLET_SCOPE,
                    required_role="Accountant / Junior Accountant",
                    label=f"军团 {corp_id} 部门 {div} 交易",
                    granted_scopes=granted,
                )
                if d_tx_err:
                    if d_tx_err.get("status") == 403 and div == 1:
                        corp_pending_warnings.setdefault(corp_id, []).append(str(d_tx_err.get("error") or ""))
                        break
                    continue
                corp_ok_any = True
                for r in d_tx:
                    tid = int(r.get("type_id") or 0)
                    qty = int(r.get("quantity") or 0)
                    px = float(r.get("unit_price") or 0.0)
                    is_buy = 1 if r.get("is_buy") else 0
                    tx_id = int(r.get("transaction_id") or 0)
                    date_iso = str(r.get("date") or "")
                    tx_rows.append(
                        (
                            "corporation",
                            corp_id,
                            div,
                            tx_id,
                            date_iso,
                            tid,
                            qty,
                            px,
                            is_buy,
                            int(r.get("location_id") or 0),
                            int(r.get("client_id") or 0),
                            int(r.get("journal_ref_id") or 0),
                            0,
                        )
                    )
                    if is_buy and tid > 0 and qty > 0:
                        lot_rows.append(("corporation", corp_id, tid, float(qty), px, "market_buy", tx_id, date_iso))

                d_j, d_j_err = await _rs._get_paged_json_async(
                    session,
                    f"{base}/corporations/{corp_id}/wallets/{div}/journal/",
                    access_token,
                    required_scope=_sc.CORP_WALLET_SCOPE,
                    required_role="Accountant / Junior Accountant",
                    label=f"军团 {corp_id} 部门 {div} 流水",
                    granted_scopes=granted,
                )
                if not d_j_err:
                    for r in d_j:
                        rt = str(r.get("ref_type") or "")
                        journal_rows.append(
                            (
                                "corporation",
                                corp_id,
                                div,
                                int(r.get("id") or 0),
                                str(r.get("date") or ""),
                                rt,
                                float(r.get("amount") or 0.0),
                                float(r["balance"]) if r.get("balance") is not None else None,
                                int(r.get("first_party_id") or 0),
                                int(r.get("second_party_id") or 0),
                                int(r.get("context_id") or 0),
                                str(r.get("context_id_type") or ""),
                                classify_journal_expense(rt),
                                0,
                            )
                        )
            if corp_ok_any:
                corp_seen.add(corp_id)

    corp_warnings = [
        w for cid_corp, msgs in corp_pending_warnings.items() if cid_corp not in corp_seen for w in msgs if w
    ]
    missing_corp_scope = any(cid_corp not in corp_seen for cid_corp in corp_missing_scope_ids)

    counts = _persist_archive_rows(
        tx_rows=tx_rows,
        journal_rows=journal_rows,
        lot_rows=lot_rows,
        owned_entity_ids=owned_ids,
    )
    return {
        "ok": True,
        **counts,
        "owned_entity_ids": sorted(owned_ids),
        "char_errors": [e for e in char_errors if e],
        "corp_warnings": corp_warnings,
        "missing_corp_wallet_scope": missing_corp_scope,
    }


def sync_wallet_archive(*, include_corp: bool = True) -> dict[str, Any]:
    """同步入口：从 ESI 增量归档全部已授权角色与小军团（部门 1..7）的钱包交易与流水。"""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_sync_wallet_archive_async(include_corp=include_corp))
    except Exception as exc:
        log.exception("同步 ESI 钱包归档失败")
        return {
            "ok": False,
            "error": str(exc),
            "transactions_added": 0,
            "journals_added": 0,
            "lots_added": 0,
            "corp_warnings": [],
            "missing_corp_wallet_scope": False,
        }
    finally:
        loop.close()
