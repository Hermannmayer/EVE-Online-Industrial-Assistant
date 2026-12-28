"""Sidecar 启动后后台静默预热高频热点缓存（不阻塞首屏就绪握手）。"""

from __future__ import annotations

import os
import threading
import time

from core.logger import log

_DEFAULT_REGION_ID = 10000002


def _run_warmup_tasks(delay_s: float) -> None:
    if delay_s > 0:
        time.sleep(delay_s)

    try:
        from services.infra.seed_bootstrap import try_repair_incomplete_ref_from_local_seed

        if try_repair_incomplete_ref_from_local_seed():
            log.info("已从本地内置种子包自动补全缺失的星门/星域静态表")
    except Exception:
        log.debug("静态库本地种子自愈跳过", exc_info=True)

    tasks: list[tuple[str, object]] = []

    def _warm_plans() -> None:
        from api.routes.industry.plans import list_plans

        list_plans(status="全部", category="")

    def _warm_pulse_overview() -> None:
        from api.routes.pulse.chains import pulse_overview

        pulse_overview(
            region_id=_DEFAULT_REGION_ID,
            days=90,
            chain_key="",
            catalog_query="",
            catalog_role="product",
        )

    def _warm_pulse_movers() -> None:
        from api.routes.pulse.chains import pulse_movers

        pulse_movers(
            region_id=_DEFAULT_REGION_ID,
            min_daily_isk=500_000_000.0,
            accounting_level=5,
            broker_level=5,
            limit=30,
        )

    def _warm_pulse_plex() -> None:
        from api.routes.pulse.plex_sp import pulse_plex

        pulse_plex(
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

    def _warm_pulse_lp() -> None:
        from api.routes.pulse.lp_store import pulse_lp

        pulse_lp(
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

    def _warm_pulse_macro() -> None:
        from api.routes.pulse.macro_mer import pulse_macro

        pulse_macro(
            region_id=_DEFAULT_REGION_ID,
            include_components=False,
            sort_by="chg_7d",
            sort_desc=True,
        )

    def _warm_query_dashboard() -> None:
        from api.routes.query.dashboard import get_dashboard

        get_dashboard(range_key="month", corp_wallet=None)

    tasks.extend(
        [
            ("/api/industry/plans", _warm_plans),
            ("/api/pulse/overview", _warm_pulse_overview),
            ("/api/pulse/movers", _warm_pulse_movers),
            ("/api/pulse/plex", _warm_pulse_plex),
            ("/api/pulse/lp", _warm_pulse_lp),
            ("/api/pulse/macro", _warm_pulse_macro),
            ("/api/query/dashboard", _warm_query_dashboard),
        ]
    )

    for label, fn in tasks:
        try:
            fn()  # type: ignore[operator]
        except Exception:
            log.debug("后台预热 %s 失败", label, exc_info=True)


def start_background_warmup(*, delay_s: float = 1.5) -> threading.Thread | None:
    """在测试环境与显式禁用外，启动低优先级后台线程预热核心缓存。"""
    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("EVE_DISABLE_WARMUP") == "1":
        return None
    thread = threading.Thread(
        target=_run_warmup_tasks,
        args=(delay_s,),
        daemon=True,
        name="eve-startup-warmup",
    )
    thread.start()
    return thread
