"""物品查询域仪表盘路由：资产走势、产线占用、挂单差异、钱包导入、ESI 同步与仪表盘设置。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

from core.logger import log
from services.infra import name_resolver, query_dashboard_service, user_settings
from services.infra.database_manager import get_db
from services.market import order_export
from services.storage import asset_snapshot_service, history_parquet_store, wallet_import

from .._i18n_text import text
from ._common import _table_exists
from ._dashboard_helpers import (
    _ASSET_SERIES,
    _RANGE_ALL_DAYS,
    _build_asset_summary,
    _compute_occupancy_payload,
    _normalize_asset_row,
    _slice_asset_series,
)
from ._orders_helpers import (
    _classify_order_changes,
    _fill_station_names_inplace,
    _load_open_orders_enriched,
    _load_plans_safe,
    _parse_amount_text,
)
from .schemas import EsiOrdersSyncRequest, MarketLogsDiffRequest, WalletPasteRequest

router = APIRouter()


@router.get("/dashboard")
def get_dashboard(range_key: str = "month", corp_wallet: bool | None = None) -> dict[str, Any]:
    """返回查询页空闲态仪表盘：产线 3 行槽位、5 线资产曲线与 5 行环比表、市场排名挂单。"""
    plans = _load_plans_safe()
    occupancy = _compute_occupancy_payload(plans)
    buy_orders, sell_orders, open_order_summary = _load_open_orders_enriched(corp_wallet)

    all_asset_rows: list[dict[str, Any]] = []
    try:
        all_asset_rows = asset_snapshot_service.load_series(days=_RANGE_ALL_DAYS)
    except Exception:
        log.warning("资产快照 load_series 失败，退回直读 asset_snapshots", exc_info=True)
        if _table_exists("user", "asset_snapshots"):
            all_asset_rows = [
                _normalize_asset_row(dict(r))
                for r in get_db().query_all("user", "SELECT * FROM asset_snapshots ORDER BY snap_date ASC LIMIT 3650")
            ]

    asset_history, baseline_row = _slice_asset_series(all_asset_rows, range_key)
    asset_summary = _build_asset_summary(asset_history, baseline_row)
    try:
        wallet_balance = float(asset_snapshot_service.get_wallet_balance() or 0.0)
        wallet_breakdown = asset_snapshot_service.get_wallet_breakdown()
    except Exception:
        log.debug("读取钱包余额失败", exc_info=True)
        wallet_balance = 0.0
        wallet_breakdown = {"personal": None, "corp": None}

    include_corp = bool(user_settings.get_include_corp_wallet()) if corp_wallet is None else bool(corp_wallet)
    return {
        "range_key": range_key,
        "include_corp_wallet": include_corp,
        "corp_wallet_setting": bool(user_settings.get_include_corp_wallet()),
        "wallet_balance": wallet_balance,
        "wallet_personal_balance": wallet_breakdown.get("personal"),
        "wallet_corp_balance": wallet_breakdown.get("corp"),
        "occupancy": occupancy,
        "buy_orders": buy_orders,
        "sell_orders": sell_orders,
        "open_order_summary": open_order_summary,
        "asset_history": asset_history,
        "asset_baseline_date": str(baseline_row.get("date") or "") if baseline_row else "",
        "asset_series_meta": [{"key": k, "label": text(*lbl), "color_token": tok} for k, lbl, tok in _ASSET_SERIES],
        "asset_summary": asset_summary,
        "parquet_ready": history_parquet_store.has_parquet_history(),
    }


@router.post("/dashboard/corp-wallet")
def set_dashboard_corp_wallet(enabled: bool = Query(...)) -> dict[str, Any]:
    """切换并持久化「含军团钱包」设置（ESI 同步时生效）。"""
    user_settings.set_include_corp_wallet(bool(enabled))
    return {"include_corp_wallet": bool(enabled)}


@router.post("/orders/marketlogs-diff")
def marketlogs_diff(req: MarketLogsDiffRequest) -> dict[str, Any]:
    """解析 EVE Marketlogs 订单导出并与当前同归属组挂单做差，可选落库记账。"""
    source_name = "clipboard"
    raw_text = req.csv_text or ""
    if not raw_text.strip() and req.use_latest_export:
        path = order_export.find_latest_export(None)
        if not path:
            return {
                "ok": False,
                "error": text(
                    "没找到订单导出文件（默认目录 Documents\\EVE\\logs\\Marketlogs）",
                    "No order export file found (default directory Documents\\EVE\\logs\\Marketlogs)",
                ),
                "changes": [],
            }
        source_name = Path(str(path)).name
        synced_at = user_settings.get_esi_orders_synced_at()
        if synced_at:
            try:
                file_ts = datetime.fromtimestamp(Path(str(path)).stat().st_mtime, tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
            except OSError:
                file_ts = ""
            if file_ts and file_ts < synced_at:
                return {
                    "ok": False,
                    "error": text(
                        f"已跳过「{source_name}」：导出时间 {file_ts} 早于上次 ESI 同步 {synced_at}",
                        f'Skipped "{source_name}": export time {file_ts} is earlier than the last ESI sync {synced_at}',
                    ),
                    "changes": [],
                }
        try:
            raw_text = order_export.read_export_text(path)
        except OSError as exc:
            log.warning("读取订单导出文件失败 path=%s", path, exc_info=True)
            return {
                "ok": False,
                "error": text(f"读取订单导出文件失败：{exc}", f"Failed to read order export file: {exc}"),
                "changes": [],
            }

    if not raw_text.strip():
        return {
            "ok": False,
            "error": text(
                "未提供订单导出文本，也未启用 use_latest_export",
                "No order export text provided and use_latest_export is not enabled",
            ),
            "changes": [],
        }

    parsed, unparsed = order_export.parse_order_export(raw_text)
    records = [query_dashboard_service.normalize_order(r) for r in parsed if isinstance(r, Mapping)]
    records = [r for r in records if int(r["order_id"])]
    if not records:
        return {
            "ok": False,
            "error": text(
                f"未解析出有效挂单（跳过 {int(unparsed)} 行）",
                f"No valid orders parsed (skipped {int(unparsed)} lines)",
            ),
            "changes": [],
            "unparsed": int(unparsed),
        }

    _fill_station_names_inplace(records)
    query_dashboard_service.fill_type_names(records)
    if name_resolver.current_item_language() == "en-US":
        with get_db().connect("ref") as ref_conn:
            name_resolver.localize_stored_item_names(ref_conn, records, id_key="type_id", name_key="type_name")
    covered = {(int(r["char_id"]), int(r["is_corp"])) for r in records}
    before = {
        int(r["order_id"]): r
        for r in query_dashboard_service.snapshot_orders()
        if (int(r["char_id"]), int(r["is_corp"])) in covered
    }
    after = {int(r["order_id"]): r for r in records}
    changes = _classify_order_changes(before, after)
    wallet_before = float(asset_snapshot_service.get_wallet_balance() or 0.0)
    estimated_delta = round(sum(float(c["delta"]) for c in changes), 2)

    if not req.apply:
        return {
            "ok": True,
            "applied": False,
            "source": source_name,
            "imported_count": len(records),
            "unparsed": int(unparsed),
            "covered_groups": [{"char_id": cid, "is_corp": corp} for cid, corp in sorted(covered)],
            "changes": changes,
            "wallet_before": wallet_before,
            "estimated_delta": estimated_delta,
            "wallet_after_estimate": round(wallet_before + estimated_delta, 2),
        }

    imported_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    query_dashboard_service.write_orders(records, imported_at)

    outcome_map: dict[int, str] = {}
    for o in req.outcomes or []:
        raw_oid = o.get("order_id") if isinstance(o, Mapping) else None
        if raw_oid is None or isinstance(raw_oid, bool):
            continue
        try:
            oid_val = int(raw_oid)
        except (TypeError, ValueError, OverflowError):
            continue
        if oid_val > 0:
            outcome_map[oid_val] = str(o.get("outcome") or "filled")
    final_outcomes: list[dict[str, Any]] = []
    from services.storage import order_inventory_bridge

    old_by_id = {int(r.get("order_id") or 0): r for r in before.values()} if isinstance(before, Mapping) else {}
    for c in changes:
        oid = int(c["order_id"])
        outcome = outcome_map.get(oid, "filled")
        is_buy = int(c["is_buy"])
        price = float(c["price"])
        vol = int(c["volume"])
        old_row = old_by_id.get(oid) or {}
        unit_cost = float(old_row.get("unit_cost") or 0.0)
        tid = int(c.get("type_id") or old_row.get("type_id") or 0)
        cid = int(old_row.get("char_id") or 0)
        # 买单挂单已冻结 Escrow，成交不再二次扣减钱包；仅卖单成交增加钱包现金
        delta_isk = round(price * vol, 2) if (outcome == "filled" and not is_buy) else 0.0
        realized_profit = (
            round((price - unit_cost) * vol, 2) if (outcome == "filled" and not is_buy and unit_cost > 0) else 0.0
        )
        order_inventory_bridge.apply_manual_hangar_settlement(
            is_buy=bool(is_buy),
            outcome=outcome,
            type_id=tid,
            volume=vol,
            price=price,
            unit_cost=unit_cost,
        )
        final_outcomes.append(
            {
                "order_id": oid,
                "outcome": outcome,
                "is_buy": is_buy,
                "price": price,
                "volume": vol,
                "delta": delta_isk,
                "new_remain": c.get("new_remain"),
                "type_id": tid,
                "char_id": cid,
                "unit_cost": unit_cost,
                "source": "marketlog",
                "realized_profit": realized_profit,
            }
        )

    wallet_delta = round(sum(float(o["delta"]) for o in final_outcomes), 2)
    if final_outcomes:
        query_dashboard_service.apply_order_outcomes_db(final_outcomes)
        query_dashboard_service.write_order_events(final_outcomes)
    if wallet_delta:
        asset_snapshot_service.adjust_wallet_balance(wallet_delta)
    snapshot = asset_snapshot_service.record_snapshot()
    return {
        "ok": True,
        "applied": True,
        "source": source_name,
        "imported_count": len(records),
        "unparsed": int(unparsed),
        "changes": changes,
        "outcomes_applied": len(final_outcomes),
        "wallet_before": wallet_before,
        "wallet_delta": wallet_delta,
        "wallet_after": float(asset_snapshot_service.get_wallet_balance() or 0.0),
        "snapshot": snapshot,
    }


@router.post("/orders/wallet-paste")
def wallet_paste(req: WalletPasteRequest) -> dict[str, Any]:
    """解析剪贴板交易流水或手填钱包余额，并可选写入配置与当日资产快照。"""
    source = "amount"
    rows_count = 0
    latest_time = ""
    if req.amount_text is not None and req.amount_text.strip():
        value = _parse_amount_text(req.amount_text)
        if value is None:
            return {
                "ok": False,
                "error": text(
                    f"钱包余额「{req.amount_text}」不是有效金额",
                    f'Wallet balance "{req.amount_text}" is not a valid amount',
                ),
            }
    else:
        source = "journal"
        parsed = wallet_import.parse_wallet_journal(req.raw_text)
        latest = wallet_import.latest_balance(parsed)
        if latest is None:
            return {
                "ok": False,
                "error": text(
                    "未识别到有效的交易记录（请在游戏「钱包 → 交易记录」Ctrl+A/C 后粘贴）",
                    "No valid journal entries recognised (copy from Wallet → Journal in game with Ctrl+A/C and paste)",
                ),
            }
        value, latest_time = latest
        rows_count = len(parsed)

    snapshot: dict[str, Any] | None = None
    if req.apply:
        asset_snapshot_service.set_wallet_balance(value)
        try:
            snapshot = asset_snapshot_service.record_snapshot(wallet=value)
        except Exception:
            log.warning("写入钱包余额后记录资产快照失败", exc_info=True)
            snapshot = None

    return {
        "ok": True,
        "applied": bool(req.apply),
        "source": source,
        "wallet_balance": value,
        "wallet_text": f"{value:,.2f}",
        "journal_rows": rows_count,
        "latest_time": latest_time,
        "snapshot": snapshot,
    }


@router.post("/orders/esi-sync")
def sync_orders_from_esi(req: EsiOrdersSyncRequest | None = None) -> dict[str, Any]:
    """提交 ESI 全部角色钱包与挂单同步后台任务（单飞去重）。"""
    from api.events import publish_event
    from api.jobs import get_job_manager
    from services.esi.esi_oauth_service import sync_all_characters_wallet_and_orders

    body = req or EsiOrdersSyncRequest()

    def _job(token: Any, report: Any) -> dict[str, Any]:
        report(0, 1, text("正在从 ESI 同步角色钱包与挂单…", "Syncing character wallets and orders from ESI…"))
        res = sync_all_characters_wallet_and_orders(
            include_corp=body.include_corp,
            progress_cb=report,
            should_stop=lambda: token.cancelled,
        )
        if res.get("ok"):
            errs = list(res.get("errors") or [])
            if errs:
                report(
                    int(res.get("chars") or 1),
                    int(res.get("chars") or 1),
                    text(
                        f"已完成同步（含 {len(errs)} 项告警）：{errs[0]}",
                        f"Sync finished with {len(errs)} warning(s): {errs[0]}",
                    ),
                )
            publish_event("query_orders_updated", res)
        return res

    job = get_job_manager().submit(
        "esi_orders_sync",
        text("ESI 同步钱包与挂单", "ESI wallet and order sync"),
        _job,
        dedup_key="esi_orders_sync",
    )
    return {"ok": True, "job_id": job.id, "status": job.status}
