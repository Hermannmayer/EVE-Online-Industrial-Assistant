"""Sidecar 启动后后台错峰静默预热高频热点缓存（不阻塞首屏且避让前台请求）。"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable

from core.logger import log

_DEFAULT_REGION_ID = 10000002
_last_foreground_ts: float = 0.0


def mark_foreground_activity() -> None:
    """记录最近一次前台 API 请求的单调时钟时间戳，供后台预热让出 GIL。"""
    global _last_foreground_ts
    _last_foreground_ts = time.monotonic()


def _wait_for_quiet_window(quiet_window_s: float, max_wait_s: float = 10.0) -> float:
    """若距上次前台请求不足 quiet_window_s，短睡让出 GIL，最多等待 max_wait_s 防饿死。"""
    if quiet_window_s <= 0:
        return 0.0
    waited = 0.0
    deadline = time.monotonic() + max(0.0, max_wait_s)
    while True:
        elapsed = time.monotonic() - _last_foreground_ts
        if _last_foreground_ts <= 0 or elapsed >= quiet_window_s:
            return waited
        remaining_quiet = quiet_window_s - elapsed
        remaining_budget = deadline - time.monotonic()
        if remaining_budget <= 0:
            return waited
        nap = min(0.5, remaining_quiet, remaining_budget)
        if nap <= 0:
            return waited
        time.sleep(nap)
        waited += nap


def _build_warmup_tasks() -> list[tuple[str, Callable[[], object]]]:
    """构建冷启动后台错峰预热任务清单（重型 overview/movers 交由前端按需加载）。"""

    def _warm_plans() -> object:
        from api.routes.industry.plans import list_plans

        return list_plans(status="全部", category="")

    def _warm_query_dashboard() -> object:
        from api.routes.query.dashboard import get_dashboard

        return get_dashboard(range_key="month", corp_wallet=None)

    def _warm_pulse_macro() -> object:
        from api.routes.pulse.macro_mer import pulse_macro

        return pulse_macro(
            region_id=_DEFAULT_REGION_ID,
            include_components=False,
            sort_by="chg_7d",
            sort_desc=True,
        )

    def _warm_pulse_plex() -> object:
        from api.routes.pulse.plex_sp import pulse_plex

        return pulse_plex(
            region_id=_DEFAULT_REGION_ID,
            days=365,
            remap_mode="mapped",
            implant_bonus=4,
            biology_level=5,
            sp_tier="5to50m",
            accounting_level=5,
            broker_level=5,
            monthly_plex=500.0,
            use_accounting_tax=True,
        )

    def _warm_pulse_lp() -> object:
        from api.routes.pulse.lp_store import pulse_lp

        return pulse_lp(
            region_id=_DEFAULT_REGION_ID,
            limit=200,
            faction="",
            corp_id=0,
            q="",
            price_basis="sell",
            offer_type="all",
            min_daily_isk=0.0,
            min_liquidity=0.0,
            min_profit=-1e18,
            sort_by="isk_per_lp",
            fav_only=False,
            favorite_corps="",
            accounting_level=5,
            broker_level=5,
            solar_system_id=None,
        )

    return [
        ("/api/industry/plans", _warm_plans),
        ("/api/query/dashboard", _warm_query_dashboard),
        ("/api/pulse/macro", _warm_pulse_macro),
        ("/api/pulse/plex", _warm_pulse_plex),
        ("/api/pulse/lp", _warm_pulse_lp),
    ]


def _run_warmup_tasks(delay_s: float, step_gap_s: float = 2.5, quiet_window_s: float = 2.0) -> None:
    if delay_s > 0:
        time.sleep(delay_s)

    try:
        from services.infra.seed_bootstrap import try_repair_incomplete_ref_from_local_seed

        if try_repair_incomplete_ref_from_local_seed():
            log.info("已从本地内置种子包自动补全缺失的星门/星域静态表")
    except Exception:
        log.debug("静态库本地种子自愈跳过", exc_info=True)

    tasks = _build_warmup_tasks()
    for idx, (label, fn) in enumerate(tasks):
        _wait_for_quiet_window(quiet_window_s)
        try:
            fn()
        except Exception:
            log.debug("后台预热 %s 失败", label, exc_info=True)
        if step_gap_s > 0 and idx < len(tasks) - 1:
            time.sleep(step_gap_s)


def start_background_warmup(
    *,
    delay_s: float = 5.0,
    step_gap_s: float = 2.5,
    quiet_window_s: float = 2.0,
) -> threading.Thread | None:
    """在测试环境与显式禁用外，启动低优先级后台线程错峰预热核心缓存。"""
    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("EVE_DISABLE_WARMUP") == "1":
        return None
    thread = threading.Thread(
        target=_run_warmup_tasks,
        args=(delay_s, step_gap_s, quiet_window_s),
        daemon=True,
        name="eve-startup-warmup",
    )
    thread.start()
    return thread
