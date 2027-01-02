"""统一 ESI 同步编排器：串联钱包挂单、已绑定机库、工业产线、财务账本与资产快照。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from core.logger import log

ALL_UNIFIED_STEPS: tuple[str, ...] = (
    "financial_ledger",
    "wallet_orders",
    "bound_hangars",
    "industry_jobs",
    "snapshot",
)


def run_unified_esi_sync(
    *,
    steps: Sequence[str] | None = None,
    force: bool = False,
    include_corp: bool | None = None,
    progress_cb: Callable[[int, int, str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """按依赖顺序执行统一 ESI 同步，单步失败隔离不阻断后续步骤。"""
    selected = (
        [str(s).strip() for s in steps if str(s).strip() in ALL_UNIFIED_STEPS] if steps else list(ALL_UNIFIED_STEPS)
    )
    if not selected:
        selected = list(ALL_UNIFIED_STEPS)

    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    def _emit(idx: int, msg: str) -> None:
        if callable(progress_cb):
            try:
                progress_cb(idx, len(selected), msg)
            except Exception:
                log.debug("统一 ESI 同步进度回调失败 msg=%s", msg, exc_info=True)

    step_results: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    priority_hangars: set[int] = set()
    ok_count = 0
    cancelled = False

    for idx, step in enumerate(selected, start=1):
        if _stopped():
            cancelled = True
            step_results[step] = {"status": "cancelled", "summary": "任务已取消"}
            continue

        try:
            if step == "wallet_orders":
                _emit(idx - 1, "正在同步钱包与挂单…")
                from services.esi import esi_oauth_service

                res = esi_oauth_service.sync_all_characters_wallet_and_orders(
                    include_corp=include_corp,
                    progress_cb=progress_cb,
                    should_stop=should_stop,
                )
                if isinstance(res, dict) and res.get("cancelled"):
                    cancelled = True
                    step_results[step] = {"status": "cancelled", "summary": "已取消"}
                    continue
                if isinstance(res, dict) and res.get("need_sync_trade_hangar") and res.get("trade_hangar_id"):
                    priority_hangars.add(int(res["trade_hangar_id"]))
                errs = list(res.get("errors") or []) if isinstance(res, dict) else []
                chars_n = int(res.get("chars") or 0) if isinstance(res, dict) else 0
                orders_n = int(res.get("orders_count") or 0) if isinstance(res, dict) else 0
                if errs:
                    errors.extend(errs)
                    step_results[step] = {
                        "status": "partial",
                        "summary": f"{chars_n} 角色 / {orders_n} 挂单（{len(errs)} 项告警）",
                        "errors": errs,
                        "data": res,
                    }
                else:
                    step_results[step] = {
                        "status": "ok",
                        "summary": f"{chars_n} 角色 / {orders_n} 挂单",
                        "data": res,
                    }
                ok_count += 1

            elif step == "bound_hangars":
                _emit(idx - 1, "正在同步已绑定 ESI 机库…")
                from services.storage import esi_hangar_sync_service

                res = esi_hangar_sync_service.sync_all_bound_hangars(
                    force=force,
                    priority_hangar_ids=priority_hangars or None,
                )
                errs = list(res.get("errors") or [])
                synced_n = int(res.get("synced") or 0)
                skipped_n = int(res.get("skipped") or 0)
                if errs:
                    errors.extend(errs)
                    step_results[step] = {
                        "status": "partial" if synced_n > 0 or skipped_n > 0 else "error",
                        "summary": f"已同步 {synced_n} / 跳过 {skipped_n}（{len(errs)} 项失败）",
                        "errors": errs,
                    }
                    if synced_n > 0 or skipped_n > 0:
                        ok_count += 1
                else:
                    step_results[step] = {
                        "status": "ok",
                        "summary": f"已同步 {synced_n} 个机库（缓存跳过 {skipped_n}）",
                    }
                    ok_count += 1

            elif step == "industry_jobs":
                _emit(idx - 1, "正在同步在制工业产线…")
                from services.industry import esi_job_sync_service

                res = esi_job_sync_service.fetch_sync_and_reconcile(scope="all")
                is_ok = bool(res.get("ok", True)) if isinstance(res, dict) else False
                errs = list(res.get("errors") or []) if isinstance(res, dict) else []
                jobs_n = len(res.get("jobs") or []) if isinstance(res, dict) else 0
                diffs_n = len(res.get("reconcile_diffs") or []) if isinstance(res, dict) else 0
                if not is_ok:
                    if errs:
                        errors.extend(errs)
                    else:
                        errors.append("工业产线同步失败")
                    step_results[step] = {
                        "status": "error",
                        "summary": errs[0] if errs else "工业产线同步失败",
                        "errors": errs,
                    }
                elif errs:
                    errors.extend(errs)
                    step_results[step] = {
                        "status": "partial",
                        "summary": f"{jobs_n} 条产线 / {diffs_n} 项待确认差异（{len(errs)} 项告警）",
                        "errors": errs,
                    }
                    ok_count += 1
                else:
                    step_results[step] = {
                        "status": "ok",
                        "summary": f"{jobs_n} 条产线 / {diffs_n} 项待确认差异",
                    }
                    ok_count += 1

            elif step == "financial_ledger":
                _emit(idx - 1, "正在归档财务账本与成本池…")
                from services.market import financial_ledger_service

                res = financial_ledger_service.sync_financial_ledger(include_corp=include_corp)
                if isinstance(res, dict) and res.get("ok"):
                    tx_n = int(res.get("transactions_added") or 0)
                    j_n = int(res.get("journals_added") or 0)
                    step_results[step] = {
                        "status": "ok",
                        "summary": f"新增交易 {tx_n} / 流水 {j_n}",
                    }
                    ok_count += 1
                else:
                    err_msg = str((res or {}).get("error") or "账本同步失败")
                    errors.append(f"财务账本: {err_msg}")
                    step_results[step] = {"status": "error", "summary": err_msg}

            elif step == "snapshot":
                _emit(idx - 1, "正在刷新总净资产快照…")
                from services.storage import asset_snapshot_service

                asset_snapshot_service.record_snapshot()
                step_results[step] = {"status": "ok", "summary": "已刷新资产快照"}
                ok_count += 1
        except Exception as exc:
            log.warning("统一 ESI 同步步骤失败 step=%s: %s", step, exc, exc_info=True)
            errors.append(f"{step}: {exc}")
            step_results[step] = {"status": "error", "summary": str(exc)}

    if cancelled:
        overall = "cancelled"
    elif errors and ok_count > 0:
        overall = "partial"
    elif errors:
        overall = "error"
    else:
        overall = "ok"

    summary_parts = [f"{k}:{v['summary']}" for k, v in step_results.items()]
    _emit(len(selected), "统一 ESI 同步完成")
    return {
        "ok": overall in ("ok", "partial"),
        "cancelled": cancelled,
        "status": overall,
        "steps": step_results,
        "errors": errors,
        "summary": "；".join(summary_parts),
    }
