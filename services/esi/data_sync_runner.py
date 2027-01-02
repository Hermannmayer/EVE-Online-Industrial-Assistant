"""统一数据同步执行器，负责多域调度、合同 ESI 回退与缓存失效广播。"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from core.constants import TRADE_HUBS
from services.esi.data_sync_config import _VALID_HISTORY_DAYS

log = logging.getLogger(__name__)

_CONTRACT_ESI_FILL_LIMIT = 150


def _resolve_deps(deps: Any | None) -> Any:
    """要求调用方显式注入或由 data_sync_service 传入协调器依赖对象（零反向依赖）。"""
    if deps is None:
        raise ValueError("run_data_sync 需要显式传入 deps（请通过 services.esi.data_sync_service.run_data_sync 调用）")
    return deps


def _sync_contracts_via_esi(
    *,
    emit: Callable[[str], None],
    should_stop: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """通过 ESI 公开合同列表 + 优先补齐交换/拍卖物品明细。"""
    from services.importers import getcontracts

    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    region_ids = [rid for _, rid in getcontracts.TRADE_REGIONS]

    def _list_cb(done: int, msg: str) -> None:
        if msg:
            emit(f"合同列表 ({done}/{len(region_ids)}): {msg}")

    counts = getcontracts.run_contract_update(region_ids, progress_cb=_list_cb, should_stop=_stopped)
    fetched_total = int(sum(counts.values()))
    if _stopped():
        return {"status": "cancelled", "summary": f"已取消（已拉取列表 {fetched_total} 条）"}

    ids_seen: set[int] = set()
    ids: list[int] = []
    for rid in region_ids:
        for ft in ("item_exchange", "auction"):
            for cid in getcontracts.list_contracts_needing_items_prioritized(rid, ft, limit=_CONTRACT_ESI_FILL_LIMIT):
                if cid not in ids_seen:
                    ids_seen.add(cid)
                    ids.append(cid)

    written_total = 0
    if ids:
        chunk_size = 30
        for start in range(0, len(ids), chunk_size):
            if _stopped():
                return {
                    "status": "cancelled",
                    "summary": f"已取消（列表 {fetched_total} 条，已补齐物品 {written_total} 行）",
                }
            batch = ids[start : start + chunk_size]

            def _fill_cb(done_sub: int, _tot_sub: int, base: int = start) -> None:
                done = min(len(ids), base + done_sub)
                emit(f"补齐合同物品明细：{done}/{len(ids)}")

            written_total += int(getcontracts.run_items_fill(batch, progress_cb=_fill_cb, should_stop=_stopped))

    return {
        "status": "ok",
        "summary": f"ESI 已同步 {fetched_total} 条合同 / 补齐 {written_total} 行物品",
    }


def _invalidate_contract_route_cache() -> None:
    """触发已注册的缓存失效回调（解除 services -> api 逆向导入）。"""
    from core.cache_generation import run_cache_invalidators

    run_cache_invalidators()


def run_data_sync(
    domains: list[str] | tuple[str, ...] | None = None,
    *,
    force: bool = False,
    only_enabled: bool = False,
    region_id: int = 10000002,
    progress_cb: Callable[[str], None] | None = None,
    price_trigger: Callable[[], Any] | None = None,
    should_stop: Callable[[], bool] | None = None,
    _db=None,
    deps: Any | None = None,
) -> dict[str, Any]:
    """统一执行指定领域的数据同步。

    - `domains=None` 时遍历全部 7 个领域（若 `only_enabled=True`，仅遍历已启用自动同步的域）；
    - `force=False`（智能增量模式）自动跳过仍在 TTL 内的新鲜领域；
    - `should_stop` 返回 True 时停止后续领域同步；
    - 完成后统一递增缓存版本号并清空 `services.market.market_chain_service` 进程级只读缓存。
    """
    ds = _resolve_deps(deps)
    cfg = ds.get_sync_config()
    if domains is None:
        selected = [
            m.key
            for m in ds.SYNC_DOMAINS
            if not only_enabled or bool(cfg["domains"].get(m.key, {}).get("enabled", m.default_enabled))
        ]
    else:
        selected = [str(d) for d in domains if str(d) in ds._DOMAIN_MAP]

    status_map = {row["key"]: row for row in ds.get_sync_status(_db=_db)}

    outcomes: dict[str, dict[str, Any]] = {}
    any_updated = False

    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    def _emit(msg: str) -> None:
        if callable(progress_cb):
            try:
                progress_cb(msg)
            except Exception:
                log.debug("同步进度回调执行失败 msg=%s", msg, exc_info=True)

    def _pct_cb(_pct: int, msg: str) -> None:
        if msg:
            _emit(str(msg))

    for key in selected:
        if _stopped():
            outcomes[key] = {"status": "cancelled", "summary": "任务已取消"}
            continue
        meta = ds._DOMAIN_MAP[key]
        d_cfg = cfg["domains"].get(key, {})
        d_opts = d_cfg.get("options") if isinstance(d_cfg.get("options"), dict) else {}
        st = status_map.get(key, {})
        if not force and st.get("isFresh"):
            outcomes[key] = {"status": "skipped", "summary": f"仍在有效期内（{st.get('ageText', '')}）"}
            continue

        _emit(f"正在同步：{meta.label} ({meta.source})…")
        try:
            if key == "prices":
                if callable(price_trigger):
                    price_trigger()
                    summary = "已异步触发实时市场价格更新（完成后生效）"
                    ds._record_sync_meta(key, "triggered", summary, _db=_db)
                    outcomes[key] = {"status": "triggered", "summary": summary, "async": True}
                else:
                    from services.importers import getprices

                    raw_regions = d_opts.get("regions")
                    target_regions = (
                        [str(r) for r in raw_regions if str(r) in TRADE_HUBS]
                        if isinstance(raw_regions, list)
                        else ["Jita"]
                    )
                    res_price = getprices.run_price_update(
                        regions=target_regions or ["Jita"],
                        progress_cb=_pct_cb if callable(progress_cb) else None,
                        should_stop=should_stop,
                    )
                    if isinstance(res_price, dict) and res_price.get("cancelled"):
                        outcomes[key] = {"status": "cancelled", "summary": "实时市场价格同步已取消"}
                    else:
                        failed_r = (res_price.get("failed_regions") or []) if isinstance(res_price, dict) else []
                        p_st = "partial" if failed_r else "ok"
                        summary = (
                            f"实时市场价格部分失败（失败星域 {len(failed_r)}）"
                            if failed_r
                            else f"实时市场价格已更新（{', '.join(target_regions or ['Jita'])}）"
                        )
                        ds._record_sync_meta(key, p_st, summary, _db=_db)
                        outcomes[key], any_updated = {"status": p_st, "summary": summary}, True

            elif key == "contracts":
                source_pref = str(d_opts.get("source") or "everef").strip().lower()
                if source_pref == "everef":
                    try:
                        from services.importers.everef_contracts import sync_everef_contracts

                        def _everef_cb(_done: int, _total: int, msg: str) -> None:
                            if msg:
                                _emit(str(msg))

                        res = sync_everef_contracts(
                            force=force,
                            progress_cb=_everef_cb if callable(progress_cb) else None,
                            should_stop=should_stop,
                        )
                        if res.get("ok"):
                            cnt, items_n = int(res.get("contracts_count") or 0), int(res.get("items_count") or 0)
                            summary = (
                                "EVE Ref 合同快照无更新（已跳过）"
                                if res.get("skipped")
                                else f"EVE Ref 已同步 {cnt} 条合同 / {items_n} 行物品"
                            )
                            _invalidate_contract_route_cache()
                            ds._record_sync_meta(key, "ok", summary, _db=_db)
                            outcomes[key], any_updated = {"status": "ok", "summary": summary}, True
                        elif _stopped():
                            outcomes[key] = {"status": "cancelled", "summary": "公开合同同步已取消"}
                        else:
                            raise RuntimeError("EVE Ref 返回未成功状态")
                    except Exception as exc:
                        log.warning("EVE Ref 合同同步失败，自动回退 ESI: %s", exc, exc_info=True)
                        _emit("EVE Ref 合同快照不可用，正在自动回退 ESI…")
                        esi_res = _sync_contracts_via_esi(emit=_emit, should_stop=should_stop)
                        summary = f"已回退 {esi_res['summary']}"
                        if esi_res["status"] == "ok":
                            _invalidate_contract_route_cache()
                            ds._record_sync_meta(key, "ok", summary, _db=_db)
                            outcomes[key], any_updated = {"status": "ok", "summary": summary}, True
                        else:
                            outcomes[key] = {"status": esi_res["status"], "summary": summary}
                else:
                    esi_res = _sync_contracts_via_esi(emit=_emit, should_stop=should_stop)
                    if esi_res["status"] == "ok":
                        _invalidate_contract_route_cache()
                        ds._record_sync_meta(key, "ok", esi_res["summary"], _db=_db)
                        outcomes[key], any_updated = {"status": "ok", "summary": esi_res["summary"]}, True
                    else:
                        outcomes[key] = esi_res

            elif key == "system_kills":
                from services.market.system_kills_service import refresh_system_kills

                res = ds._run_coro(refresh_system_kills(force=force))
                cnt = len(res) if isinstance(res, dict) else 0
                summary = f"已更新 {cnt} 个星系击杀热度"
                ds._record_sync_meta(key, "ok", summary, _db=_db)
                outcomes[key] = {"status": "ok", "summary": summary}
                any_updated = True

            elif key == "character_esi":
                conn_mgr = _db or ds.get_db()
                char_count = 0
                with conn_mgr.connect("user") as uconn:
                    if ds._table_exists(uconn, "esi_tokens"):
                        row = uconn.execute("SELECT COUNT(*) FROM esi_tokens").fetchone()
                        char_count = int(row[0] or 0) if row else 0
                if char_count <= 0:
                    summary = "未检测到已授权 ESI 角色，已跳过"
                    ds._record_sync_meta(key, "skipped", summary, _db=_db)
                    outcomes[key] = {"status": "skipped", "summary": summary}
                else:
                    from services.esi import unified_esi_sync

                    def _char_cb(_done: int, _total: int, msg: str) -> None:
                        if msg:
                            _emit(str(msg))

                    raw_steps = d_opts.get("steps")
                    step_list = [str(s) for s in raw_steps] if isinstance(raw_steps, list) else None
                    res = unified_esi_sync.run_unified_esi_sync(
                        steps=step_list,
                        force=force,
                        include_corp=None,
                        progress_cb=_char_cb if callable(progress_cb) else None,
                        should_stop=should_stop,
                    )
                    if isinstance(res, dict) and res.get("cancelled"):
                        outcomes[key] = {"status": "cancelled", "summary": "角色与 ESI 统一同步已取消"}
                    else:
                        u_st = str((res or {}).get("status") or "ok")
                        summary = str((res or {}).get("summary") or "统一 ESI 同步完成")
                        char_errs = list((res or {}).get("errors") or []) if isinstance(res, dict) else []
                        ds._record_sync_meta(key, u_st, summary, _db=_db)
                        out_entry: dict[str, Any] = {"status": u_st, "summary": summary}
                        if char_errs:
                            out_entry["errors"] = char_errs
                        outcomes[key] = out_entry
                        if u_st in ("ok", "partial"):
                            any_updated = True

            elif key == "history":
                from services.importers.everef_history import DEFAULT_TRADE_HUB_REGION_IDS, sync_everef_history

                raw_days = d_opts.get("days", 30)
                days = int(raw_days) if int(raw_days) in _VALID_HISTORY_DAYS else 30

                def _hist_cb(done_n: int, tot_n: int, day_s: str) -> None:
                    _emit(f"同步市场日线历史 ({done_n}/{tot_n}): {day_s}")

                res = sync_everef_history(
                    region_ids=list(DEFAULT_TRADE_HUB_REGION_IDS),
                    days=days,
                    progress_cb=_hist_cb if callable(progress_cb) else None,
                    should_stop=should_stop,
                )
                if isinstance(res, dict) and res.get("cancelled"):
                    outcomes[key] = {"status": "cancelled", "summary": "市场日线历史同步已取消"}
                    continue
                if isinstance(res, dict):
                    days_n = int(res.get("days_synced") or res.get("days_imported") or 0)
                    rows_n = int(res.get("rows_written") or res.get("rows_imported") or 0)
                    summary = f"补齐 {days_n} 天历史（{rows_n} 条）"
                else:
                    summary = "历史日线补齐完成"
                try:
                    from services.market.market_index_service import rebuild_market_index_daily

                    rebuild_market_index_daily(region_id=region_id)
                except Exception:
                    log.warning("历史同步后刷新 market_index_daily 失败（已忽略，读路径会自动兜底）", exc_info=True)
                ds._record_sync_meta(key, "ok", summary, _db=_db)
                outcomes[key] = {"status": "ok", "summary": summary}
                any_updated = True

            elif key == "industry":
                from services.importers import getindustry

                res = ds._run_coro(
                    getindustry.run_industry_update(progress_cb=_pct_cb if callable(progress_cb) else None)
                )
                summary = "星系工业成本指数已更新"
                if isinstance(res, dict) and res.get("systems"):
                    summary = f"已更新 {int(res['systems'])} 个星系工业成本指数"
                ds._record_sync_meta(key, "ok", summary, _db=_db)
                outcomes[key] = {"status": "ok", "summary": summary}
                any_updated = True

            elif key == "lp_store":
                from services.importers.getlpstore import sync_lp_store_offers

                def _lp_cb(_done_n: int, _tot_n: int, msg: str) -> None:
                    if msg:
                        _emit(str(msg))

                res = sync_lp_store_offers(
                    progress_cb=_lp_cb if callable(progress_cb) else None,
                    should_stop=should_stop,
                )
                if isinstance(res, dict) and res.get("cancelled"):
                    outcomes[key] = {"status": "cancelled", "summary": "LP 商店目录同步已取消"}
                    continue
                if isinstance(res, dict) and res.get("ok") is False:
                    lp_st, summary = (
                        "error",
                        str(res.get("error") or f"LP 商店同步失败（失败军团 {int(res.get('failed_corps') or 0)}）"),
                    )
                elif isinstance(res, dict):
                    cnt = int(res.get("offers_count") or res.get("total_offers") or 0)
                    corps = int(res.get("synced_corps") or res.get("corps_synced") or res.get("corps_count") or 0)
                    lp_st, summary = (
                        ("partial" if int(res.get("failed_corps") or 0) > 0 else "ok"),
                        f"已同步 {corps} 家军团 / {cnt} 条 LP 兑换",
                    )
                else:
                    lp_st, summary = "ok", "LP 商店目录已更新"
                ds._record_sync_meta(key, lp_st, summary, _db=_db)
                outcomes[key], any_updated = {"status": lp_st, "summary": summary}, any_updated or lp_st != "error"

        except Exception as exc:
            log.warning("数据同步失败 domain=%s: %s", key, exc, exc_info=True)
            err_msg = f"失败：{exc}"
            ds._record_sync_meta(key, "error", err_msg, _db=_db)
            outcomes[key] = {"status": "error", "summary": err_msg, "error": str(exc)}

    if any_updated:
        gen = ds.bump_cache_generation(_emit=False)
        try:
            from core.cache_generation import run_cache_invalidators
            from services.market.market_chain_service import clear_market_chain_caches

            clear_market_chain_caches()
            run_cache_invalidators()
        except Exception:
            log.debug("清理 market_chain 缓存失败", exc_info=True)
        if outcomes.get("history", {}).get("status") in ("ok", "partial"):
            try:
                from services.importers.everef_history import DEFAULT_TRADE_HUB_REGION_IDS
                from services.market.market_chain_service import refresh_chain_daily

                for hub_rid in DEFAULT_TRADE_HUB_REGION_IDS:
                    try:
                        refresh_chain_daily(region_id=int(hub_rid), days=180, _db=_db)
                    except Exception:
                        log.warning("预热五大枢纽产业链物化表失败 region_id=%s", hub_rid, exc_info=True)
            except Exception:
                log.warning("预热五大枢纽产业链物化表整体失败", exc_info=True)
        updated_domains = [k for k, v in outcomes.items() if v.get("status") in ("ok", "partial")]
        ds._emit_sync_event(updated_domains, gen)

    return {
        "updated": any_updated,
        "cache_generation": ds.get_cache_generation(),
        "outcomes": outcomes,
        "statuses": ds.get_sync_status(_db=_db),
    }
