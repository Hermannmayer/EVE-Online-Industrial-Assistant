"""市场大盘晴雨表/脑浆持仓、K线历史、LP商店与 0-Token 预警委托模块。"""

from __future__ import annotations

import os
from typing import Any

from core.logger import log
from core.paths import data_dir
from ui_qml.bridge import market_pulse_barometer as _barometer_mod
from ui_qml.bridge.market_pulse_cache import _atomic_write_json, _read_json, _read_settings, _write_settings
from ui_qml.bridge.market_pulse_formatters import (
    _DASH,
    BAROMETER_DAY_OPTIONS,
    DEFAULT_BAROMETER_DAYS,
    ITEM_RANGE_DAYS,
    _as_float,
    _calc_sales_tax_pct,
    _change_at,
    _chg_token,
    _contrast_color,
    _isk_compact,
    _num,
    _pct,
    _share,
    _short_date,
)


def _mpb() -> Any:
    from ui_qml.bridge import market_pulse_bridge as _m

    return _m


def _reload_barometer_sync(self) -> None:
    sales_tax_pct = _calc_sales_tax_pct(self._tax_accounting)
    # 优先纯内存重算（零 SQLite 查库，<1ms，彻底消除点击属性/脑插/生物学卡死）
    if self._raw_barometer_cache:
        try:
            chain_svc = _mpb()._chain_service()
            recompute_fn = getattr(chain_svc, "recompute_economic_barometer_in_memory", None)
            if callable(recompute_fn):
                recomputed = recompute_fn(
                    self._raw_barometer_cache,
                    days=self._barometer_days,
                    remap_mode=self._sp_remap_mode,
                    implant_bonus=self._sp_implant_bonus,
                    biology_level=self._sp_biology_level,
                    sp_tier=self._sp_tier,
                    sales_tax_pct=sales_tax_pct,
                    monthly_plex=self._sp_monthly_plex,
                )
                if isinstance(recomputed, dict) and recomputed:
                    self._apply_barometer(recomputed, update_cache=False)
                    self.barometerChanged.emit()
                    return
        except Exception:
            log.debug("纯内存重算经济晴雨表回退到查库", exc_info=True)

    raw: dict[str, Any] = {}
    try:
        chain_svc = _mpb()._chain_service()
        fn = getattr(chain_svc, "get_economic_barometer", None)
        if callable(fn):
            try:
                raw = dict(
                    fn(
                        region_id=self._region_id(),
                        days=max(365, self._barometer_days),
                        remap_mode=self._sp_remap_mode,
                        implant_bonus=self._sp_implant_bonus,
                        biology_level=self._sp_biology_level,
                        sp_tier=self._sp_tier,
                        sales_tax_pct=sales_tax_pct,
                        monthly_plex=self._sp_monthly_plex,
                    )
                    or {}
                )
            except TypeError:
                try:
                    raw = dict(fn(region_id=self._region_id(), days=self._barometer_days) or {})
                except TypeError:
                    raw = dict(fn(region_id=self._region_id()) or {})
    except Exception:
        log.exception("刷新经济晴雨表失败 days=%s", self._barometer_days)
        raw = {}
    self._apply_barometer(raw, update_cache=True)
    self.barometerChanged.emit()


def setTaxSkills(self, accounting: int, broker: int) -> None:
    """设置角色税率技能等级（会计学 / 经纪人关系学）并刷新晴雨表与 LP 兑换率。"""
    self._tax_accounting = max(0, min(5, int(accounting)))
    self._tax_broker = max(0, min(5, int(broker)))
    self._reload_barometer_sync()
    self.filterLpStoreV2(
        self._lp_selected_faction,
        self._lp_selected_corp_id,
        self._lp_min_daily_isk,
        self._lp_price_mode,
        self._lp_search_query,
        self._lp_offer_type,
    )


def setBarometerDays(self, days: int) -> None:
    """切换 PLEX / 脑浆晴雨表时间窗口：90 / 180 / 365 天。"""
    target = int(days or DEFAULT_BAROMETER_DAYS)
    if target not in BAROMETER_DAY_OPTIONS:
        target = DEFAULT_BAROMETER_DAYS
    if target == self._barometer_days and self._barometer.get("days") == target:
        return
    self._barometer_days = target
    self._reload_barometer_sync()


def setSpProfile(self, remap_mode: str, implant_bonus: int, biology_level: int, sp_tier: str) -> None:
    """切换技能训练与注入器档位画像并重算 SP 获取成本表。"""
    self._sp_remap_mode = str(remap_mode or "optimal")
    self._sp_implant_bonus = max(0, min(5, int(implant_bonus)))
    self._sp_biology_level = max(0, min(5, int(biology_level)))
    self._sp_tier = str(sp_tier or "50m_80m")
    self._reload_barometer_sync()


def setSpMonthlyPlex(self, plex_count: float) -> None:
    """设置自定义月卡 PLEX 折算数量（50..1000）并纯内存重算晴雨表（<1ms）。"""
    val = max(50.0, min(1000.0, float(plex_count or 500.0)))
    if abs(val - self._sp_monthly_plex) < 1e-6:
        return
    self._sp_monthly_plex = val
    self._reload_barometer_sync()


def _sp_holdings_path(self) -> str:
    return os.path.join(data_dir(), "sp_holdings_cost.json")


def _load_sp_holdings_disk(self) -> dict[str, Any]:
    raw = _read_json(self._sp_holdings_path())
    return {
        "plexQty": int(_as_float(raw.get("plexQty")) or 0),
        "plexCost": float(_as_float(raw.get("plexCost")) or 0.0),
        "extQty": int(_as_float(raw.get("extQty")) or 0),
        "extCost": float(_as_float(raw.get("extCost")) or 0.0),
        "injQty": int(_as_float(raw.get("injQty")) or 0),
        "injCost": float(_as_float(raw.get("injCost")) or 0.0),
    }


def spHoldings(self) -> dict[str, Any]:
    h = dict(self._sp_holdings)
    plex_p = _as_float(self._raw_barometer_cache.get("plex_price")) or 0.0
    ext_p = _as_float(self._raw_barometer_cache.get("extractor_price")) or 0.0
    inj_p = _as_float(self._raw_barometer_cache.get("injector_price")) or 0.0
    tax_rate = _calc_sales_tax_pct(self._tax_accounting) / 100.0

    def _calc_row(label: str, qty: int, cost: float, mkt: float) -> dict[str, Any]:
        pnl_unit = (mkt * (1.0 - tax_rate) - cost) if (mkt > 0 and cost > 0) else 0.0
        pnl_total = pnl_unit * qty if qty > 0 else 0.0
        pnl_pct = (pnl_unit / cost * 100.0) if (mkt > 0 and cost > 0) else None
        return {
            "label": label,
            "qty": qty,
            "cost": cost,
            "costText": _isk_compact(cost) if cost > 0 else _DASH,
            "mktText": _isk_compact(mkt) if mkt > 0 else _DASH,
            "pnlTotal": pnl_total,
            "pnlTotalText": (_isk_compact(pnl_total) if pnl_total >= 0 else ("-" + _isk_compact(abs(pnl_total))))
            if (qty > 0 and cost > 0 and mkt > 0)
            else _DASH,
            "pnlPctText": _pct(pnl_pct) if pnl_pct is not None else _DASH,
            "pnlToken": _chg_token(pnl_pct),
        }

    rows = [
        _calc_row("PLEX", h["plexQty"], h["plexCost"], plex_p),
        _calc_row("技能提取器", h["extQty"], h["extCost"], ext_p),
        _calc_row("大型技能注入器", h["injQty"], h["injCost"], inj_p),
    ]
    has_active_holding = any(
        (int(r.get("qty") or 0) > 0 and float(r.get("cost") or 0.0) > 0.0 and r.get("mktText") != _DASH)
        for r in rows
    )
    total_pnl = sum(r["pnlTotal"] for r in rows)
    h["rows"] = rows
    h["totalPnlText"] = (
        (
            "0 ISK"
            if total_pnl == 0
            else (_isk_compact(total_pnl) if total_pnl > 0 else ("-" + _isk_compact(abs(total_pnl))))
        )
        if (has_active_holding or total_pnl != 0)
        else _DASH
    )
    h["totalPnlToken"] = "ACCENT_GREEN" if total_pnl > 0 else ("ACCENT_RED" if total_pnl < 0 else "TEXT_SECONDARY")
    return h


def _rebuild_brain_chart_series(self) -> None:
    """仅基于已缓存的拔脑序列重建图表曲线（切模式/切角色数不重跑 _reload_barometer_sync）。"""
    _barometer_mod.rebuild_brain_chart_series_state(self)
    self.barometerChanged.emit()


def setBrainChartMode(self, mode: str) -> None:
    m = str(mode or "tube").strip()
    if m not in ("tube", "monthly_gross", "monthly_net"):
        m = "tube"
    if m != self._brain_chart_mode:
        self._brain_chart_mode = m
        if self._raw_barometer_cache or any(self._brain_chart_series_raw.values()):
            self._rebuild_brain_chart_series()
        else:
            self._reload_barometer_sync()


def setSpCharCount(self, count: int) -> None:
    n = max(1, min(50, int(count or 1)))
    if n != self._sp_char_count:
        self._sp_char_count = n
        if self._raw_barometer_cache or any(self._brain_chart_series_raw.values()):
            self._rebuild_brain_chart_series()
        else:
            self._reload_barometer_sync()


def setSpHoldings(
    self,
    plex_qty: int,
    plex_cost: float,
    ext_qty: int,
    ext_cost: float,
    inj_qty: int,
    inj_cost: float,
) -> None:
    """保存用户自定义的 PLEX / 脑抽 / 脑浆持仓量与买入均价并纯内存重算浮盈。"""
    self._sp_holdings = {
        "plexQty": max(0, int(plex_qty or 0)),
        "plexCost": max(0.0, float(plex_cost or 0.0)),
        "extQty": max(0, int(ext_qty or 0)),
        "extCost": max(0.0, float(ext_cost or 0.0)),
        "injQty": max(0, int(inj_qty or 0)),
        "injCost": max(0.0, float(inj_cost or 0.0)),
    }
    try:
        _atomic_write_json(self._sp_holdings_path(), self._sp_holdings)
    except Exception:
        log.warning("保存 PLEX/脑浆持仓失败", exc_info=True)
    self.barometerChanged.emit()


def loadSpHoldingsFromAssets(self) -> None:
    """从本地机库库存自动读取 PLEX(44992) / 脑抽(40519) / 大脑浆(40520) 持有数量。"""
    try:
        from services import inventory_manager

        hangars = inventory_manager.get_hangars() or []
        counts = {44992: 0, 40519: 0, 40520: 0}
        for hg in hangars:
            hid = int(hg.get("id") or 0)
            if hid <= 0:
                continue
            for row in inventory_manager.get_inventory_rows(hid) or []:
                tid = int(row.get("type_id") or 0)
                if tid in counts:
                    counts[tid] += int(row.get("quantity") or 0)
        self._sp_holdings["plexQty"] = counts[44992]
        self._sp_holdings["extQty"] = counts[40519]
        self._sp_holdings["injQty"] = counts[40520]
        try:
            _atomic_write_json(self._sp_holdings_path(), self._sp_holdings)
        except Exception:
            log.warning("保存同步后的 PLEX/脑浆持仓失败", exc_info=True)
        self.barometerChanged.emit()
    except Exception:
        log.debug("从机库读取 PLEX/脑浆持仓失败", exc_info=True)


def selectKlineItem(self, typeId: int) -> None:
    """加载单个物品 K 线/分时数据并切换 chartMode='kline'（带 64 条 LRU 缓存与版本号校验）。"""
    tid = int(typeId or 0)
    if tid <= 0:
        return
    cache_key = (tid, int(self._region_id()), int(self._range_days or 180))
    kline_gen = self._current_cache_gen()
    cached_entry = self._kline_cache.get(cache_key)
    if isinstance(cached_entry, dict) and cached_entry.get("_gen") == kline_gen:
        # LRU touch
        self._kline_cache.pop(cache_key, None)
        self._kline_cache[cache_key] = cached_entry
        raw = dict(cached_entry.get("raw") or {})
    else:
        raw = {}
        try:
            chain_svc = _mpb()._chain_service()
            fn = getattr(chain_svc, "get_item_kline", None)
            if callable(fn):
                try:
                    raw = dict(fn(tid, region_id=self._region_id(), days=self._range_days or 180) or {})
                except TypeError:
                    raw = dict(fn(tid, region_id=self._region_id()) or {})
        except Exception:
            log.exception("读取物品 K 线失败 type_id=%s", tid)
            raw = {}
        if len(self._kline_cache) >= 64 and cache_key not in self._kline_cache:
            oldest = next(iter(self._kline_cache))
            self._kline_cache.pop(oldest, None)
        self._kline_cache[cache_key] = {"_gen": kline_gen, "raw": dict(raw)}
    candles = list(raw.get("candles") or [])
    dates = [_short_date(str(d)) for d in (raw.get("dates") or [c.get("date", "") for c in candles])]
    price_val = raw.get("price")
    if price_val is None and candles:
        price_val = candles[-1].get("close")
    chg1_val = raw.get("chg_1d") if "chg_1d" in raw else raw.get("chg1d")
    if chg1_val is None and candles:
        chg1_val = candles[-1].get("chg_pct")
    self._kline_data = {
        "type_id": tid,
        "name": str(raw.get("name") or tid),
        "priceText": _num(price_val),
        "chg1dText": _pct(chg1_val),
        "chg1dToken": _chg_token(chg1_val),
        "dates": dates,
        "candles": candles,
        "intraday": list(raw.get("intraday") or []),
        "refLines": list(raw.get("ref_lines") or raw.get("refLines") or []),
    }
    self._kline_ref_lines = self._load_industrial_anchors(tid)
    self.klineRefLinesChanged.emit()
    self._chart_mode = "kline"
    self.chartChanged.emit()


def filterLpStore(self, faction: str, corp_id: int, min_daily_isk: float, price_mode: str, query: str) -> None:
    """按势力 / 公司 / 最低日成交额 / 价格口径 / 关键词筛选 LP 商店兑换率。"""
    self.filterLpStoreV2(faction, corp_id, min_daily_isk, price_mode, query, self._lp_offer_type)


def filterLpStoreV2(
    self,
    faction: str,
    corp_id: int,
    min_daily_isk: float,
    price_mode: str,
    query: str,
    offer_type: str = "all",
) -> None:
    """按势力 / 公司 / 最低日成交额 / 价格口径 / 关键词 / 兑换类型筛选 LP 商店兑换率。"""
    self._lp_selected_faction = str(faction or "").strip()
    try:
        self._lp_selected_corp_id = max(0, int(corp_id or 0))
    except (TypeError, ValueError):
        self._lp_selected_corp_id = 0
    try:
        self._lp_min_daily_isk = max(0.0, float(min_daily_isk or 0.0))
    except (TypeError, ValueError):
        self._lp_min_daily_isk = 0.0
    self._lp_price_mode = str(price_mode or "sell").strip() or "sell"
    self._lp_search_query = str(query or "").strip()
    self._lp_offer_type = str(offer_type or "all").strip() or "all"
    sales_tax_pct = _calc_sales_tax_pct(self._tax_accounting)
    if self._lp_full_rows:
        self._apply_lp_memory_filter(sales_tax_pct=sales_tax_pct)
        self.lpChanged.emit()
        return

    raw: dict[str, Any] = {}
    try:
        lp_svc = _mpb()._lp_store_service()
        fn = getattr(lp_svc, "get_lp_exchange_rates", None)
        if callable(fn):
            try:
                raw = dict(
                    fn(
                        region_id=self._region_id(),
                        limit=0,
                        sales_tax_pct=sales_tax_pct,
                    )
                    or {}
                )
            except TypeError:
                raw = dict(fn(region_id=self._region_id()) or {})
    except Exception:
        log.exception("筛选 LP 商店兑换率失败")
        raw = {}
    self._apply_lp_rates(raw, is_full_load=True)
    self.lpChanged.emit()


def syncLpStore(self) -> None:
    """后台线程同步公开 LP 表。"""
    if self._lp_sync_busy:
        return
    self._lp_sync_busy = True
    self._status_text = "正在同步公开 LP 商店数据…"
    self.lpChanged.emit()
    self.refreshStateChanged.emit()

    from ui_qml.workers.trade_workers import spawn

    worker = _mpb().LpSyncWorker(self._region_id())
    self._lp_worker = worker
    worker.finished_signal.connect(self._on_lp_synced)
    worker.failed_signal.connect(self._on_lp_failed)
    spawn(worker)


def _on_lp_synced(self, rates: object) -> None:
    self._lp_sync_busy = False
    self._lp_worker = None
    has_active_filter = bool(
        self._lp_selected_faction
        or self._lp_selected_corp_id
        or self._lp_min_daily_isk > 0
        or self._lp_price_mode != "sell"
        or self._lp_search_query
        or self._lp_offer_type != "all"
    )
    if has_active_filter:
        self.filterLpStoreV2(
            self._lp_selected_faction,
            self._lp_selected_corp_id,
            self._lp_min_daily_isk,
            self._lp_price_mode,
            self._lp_search_query,
            self._lp_offer_type,
        )
    else:
        self._apply_lp_rates(dict(rates or {}) if isinstance(rates, dict) else {})
    self._status_text = f"LP 数据已同步（{len(self._lp_rates.get('rows') or [])} 条）"
    self.lpChanged.emit()
    self.refreshStateChanged.emit()


def _on_lp_failed(self, message: str) -> None:
    self._lp_sync_busy = False
    self._lp_worker = None
    self._status_text = f"同步 LP 数据失败：{message}"
    self.lpChanged.emit()
    self.refreshStateChanged.emit()


def syncEverefHistory(self, days: int = 90) -> None:
    """后台线程从 EVE Ref 快速补齐历史行情，完成后刷新产业链。"""
    if self._everef_busy:
        return
    target_days = max(1, int(days or 90))
    self._everef_busy = True
    self._status_text = f"正在从 EVE Ref 补齐最近 {target_days} 天历史…"
    self.busyChanged.emit()
    self.refreshStateChanged.emit()

    from ui_qml.workers.trade_workers import spawn

    worker = _mpb().EverefSyncWorker(self._region_id(), days=target_days)
    self._everef_worker = worker
    worker.finished_signal.connect(lambda result, d=target_days: self._on_everef_synced(result, d))
    worker.failed_signal.connect(self._on_everef_failed)
    spawn(worker)


def _on_everef_synced(self, result: object, days: int = 90) -> None:
    self._everef_busy = False
    self._everef_worker = None
    if isinstance(result, dict):
        written = int(_as_float(result.get("written") or result.get("rows_written") or result.get("inserted")) or 0)
    else:
        written = int(_as_float(result) or 0)
    self._status_text = f"EVE Ref 补齐 {days} 天历史（写入 {written} 条）"
    self.busyChanged.emit()
    self.refreshStateChanged.emit()
    self.refreshChains()


def _on_everef_failed(self, message: str) -> None:
    self._everef_busy = False
    self._everef_worker = None
    self._status_text = f"EVE Ref 历史补齐失败：{message}"
    self.busyChanged.emit()
    self.refreshStateChanged.emit()


def pointDetail(self, index: int) -> dict:
    """主图上钉住第 index 天 → 明细条的数据（日期 + 各指数的点位与 1/7/30 日涨跌）。

    口径：点位是**指数自身**（基期=100）的值；涨跌按同一序列的前第 N 个点算百分比。
    开了「7 日均线」也只报原始点位 —— 均线是平滑结果，拿它当「那一天的真实值」会骗人。
    """
    idx = int(index)
    if idx < 0 or not self._series:
        return {}
    date = self._series_dates[idx] if idx < len(self._series_dates) else ""
    rows: list[dict] = []
    for line in self._series:
        points = line.get("points") or []
        if idx >= len(points):
            continue
        value = _as_float(points[idx].get("y"))
        chg1 = _change_at(points, idx, 1)
        chg7 = _change_at(points, idx, 7)
        chg30 = _change_at(points, idx, 30)
        rows.append(
            {
                "key": str(line.get("key") or ""),
                "label": str(line.get("label") or line.get("key") or ""),
                "token": str(line.get("token") or ""),
                "valueText": _num(value),
                "chg1Text": _pct(chg1),
                "chg1Token": _chg_token(chg1),
                "chg7Text": _pct(chg7),
                "chg7Token": _chg_token(chg7),
                "chg30Text": _pct(chg30),
                "chg30Token": _chg_token(chg30),
            }
        )
    return {"date": date, "shortDate": _short_date(date), "rows": rows}


def rangeStats(self, fromIndex: int, toIndex: int) -> dict:
    """主图上框选一段 → 区间统计（起止日期 + 各指数的涨跌 / 最高 / 最低 / 波动幅度）。

    口径（与 `pointDetail` 同一套序列）：
      * 数据用**当前显示窗口**的 `_series`，日期取与点一一对应的 `_series_dates`；
      * 区间统计用**原始点位**，不是 7 日均线 —— 均线是平滑结果，拿它算最高/最低
        会把波动抹平（与 `pointDetail` 只报原始点位同一条理由）；
      * `days` 是区间内的**交易日个数**（`to − from + 1`），不是日历天；
      * 涨跌 = (末点 / 首点 − 1) × 100，首点为 0 或区间内不足 2 点 → `—`；
      * 波动幅度 = (最高 − 最低) / 最低，最低为 0 → `—`。

    下标先夹到 `[0, len-1]` 并保证 `from <= to`（越界/反向不报错，按最近的有效端点算）；
    完全没有序列（没加载/空态）才返回 `{"ok": False, "rows": []}`。
    """
    if not self._series or not self._series_dates:
        return {"ok": False, "rows": []}
    last = len(self._series_dates) - 1
    start = max(0, min(last, fromIndex))
    end = max(0, min(last, toIndex))
    if start > end:
        start, end = end, start
    rows: list[dict] = []
    for line in self._series:
        points = list(line.get("points") or [])[start : end + 1]
        values = [value for value in (_as_float(point.get("y")) for point in points) if value is not None]
        high = max(values) if values else None
        low = min(values) if values else None
        # 末点对首点：`back` 取整段长度；不足 2 点时 `_change_at` 自己返回 None
        chg = _change_at(points, len(points) - 1, len(points) - 1)
        # 波动幅度看最高/最低的相对差：首末涨跌为 0 的一段也可能上下大幅震荡
        spread = None if high is None or low is None or low == 0 else (high - low) / low
        rows.append(
            {
                "key": str(line.get("key") or ""),
                "label": str(line.get("label") or line.get("key") or ""),
                "token": str(line.get("token") or ""),
                "chgText": _pct(chg),
                "chgToken": _chg_token(chg),
                "highText": _num(high),
                "lowText": _num(low),
                "rangeText": _share(spread),
            }
        )
    return {
        "ok": True,
        "fromDate": str(self._series_dates[start]),
        "toDate": str(self._series_dates[end]),
        "days": end - start + 1,
        "rows": rows,
    }


def setItemHistoryRange(self, index: int) -> None:
    """切抽屉里物品走势的时间粒度（只切已读到的点，不重读库）。"""
    idx = max(0, min(len(ITEM_RANGE_DAYS) - 1, int(index)))
    if idx == self._item_range_index:
        return
    self._item_range_index = idx
    try:
        settings = _read_settings()
        settings["item_range_index"] = idx
        _write_settings(settings)
    except Exception:
        log.exception("保存物品走势粒度失败")
    self._rebuild_item_history()
    self.detailChanged.emit()


def _load_item_history(self, type_id: int, name: str) -> None:
    """读一次该物品的 price_history（单 type ≤180 行，毫秒级，不必开线程）。"""
    self._item_name = str(name)
    self._item_raw = []
    try:
        from services.price_history import get_cached_history

        cached = get_cached_history(int(type_id), self._region_id())
        if cached:
            self._item_raw = [
                (
                    str(r.get("date") or ""),
                    float(r.get("average") or 0.0),
                    float(r.get("volume") or 0.0),
                    float(r.get("highest") or r.get("average") or 0.0),
                    float(r.get("lowest") or r.get("average") or 0.0),
                )
                for r in cached
            ]
    except Exception:
        log.debug("读取物品高低价历史缓存失败，退回 read_history", exc_info=True)
    if not self._item_raw:
        try:
            from services.price_history import read_history

            raw = list(read_history(int(type_id), self._region_id()) or [])
            self._item_raw = [
                (str(d), float(avg or 0.0), float(vol or 0.0), float(avg or 0.0), float(avg or 0.0))
                for d, avg, vol in raw
            ]
        except Exception:
            log.exception("读取物品成交历史失败：%s", name)
            self._item_raw = []
    self._rebuild_item_history()


def _rebuild_item_history(self) -> None:
    """按当前粒度切物品走势的点（与主图 _rebuild_series 同构）。"""
    days = ITEM_RANGE_DAYS[self._item_range_index]
    rows = self._item_raw[-days:] if days > 0 else list(self._item_raw)
    prices: list[dict] = []
    volumes: list[dict] = []
    band: list[dict] = []
    vol_bars: list[float] = []
    candles: list[dict] = []
    labels: list[str] = []
    prev_close: float | None = None
    for i, row in enumerate(rows):
        day = str(row[0])
        avg = float(row[1])
        vol = float(row[2])
        hi = float(row[3]) if len(row) > 3 else avg
        lo = float(row[4]) if len(row) > 4 else avg
        op = prev_close if (prev_close is not None and prev_close > 0) else avg
        chg_pct = ((avg / prev_close - 1.0) * 100.0) if (prev_close is not None and prev_close > 0) else 0.0
        prev_close = avg
        prices.append({"x": i, "y": avg})
        volumes.append({"x": i, "y": vol})
        band.append({"hi": hi, "lo": lo})
        vol_bars.append(vol)
        candles.append(
            {
                "date": day,
                "open": op,
                "close": avg,
                "high": max(hi, op, avg),
                "low": min(lo, op, avg),
                "volume": vol,
                "turnover": avg * vol,
                "chg_pct": chg_pct,
            }
        )
        labels.append(_short_date(day))
    self._item_history = [{"label": "成交均价", "token": "PRIMARY", "points": prices, "note": ""}] if prices else []
    self._item_volume = (
        [{"label": "成交量", "token": "ACCENT_CYAN", "points": volumes, "note": ""}] if volumes else []
    )
    self._item_price_band = band
    self._item_volume_bars = vol_bars
    self._item_candles = candles
    self._item_labels = labels
    ref_lines: list[dict] = []
    buy_p = _as_float(self._advice.get("buyPrice"))
    sell_p = _as_float(self._advice.get("sellPrice"))
    if buy_p is not None and buy_p > 0:
        ref_lines.append({"value": buy_p, "label": f"买一 {_num(buy_p)}", "color": _contrast_color("ACCENT_GREEN")})
    if sell_p is not None and sell_p > 0:
        ref_lines.append({"value": sell_p, "label": f"卖一 {_num(sell_p)}", "color": _contrast_color("ACCENT_RED")})
    self._item_ref_lines = ref_lines
    if rows:
        self._item_note = f"{self._item_name} · 成交均价（含高低带/成交量）· 最近 {len(rows)} 个交易日"
    else:
        self._item_note = f"{self._item_name}：本地没有成交历史（先在顶栏「更新价格」）"


def getLpBpcBreakdown(self, bpc_type_id: int, runs: int = 1) -> dict[str, Any]:
    """调用 bom_cost_engine.get_bpc_material_gaps 获取 LP BPC 造船材料与机库缺口明细。"""
    tid = int(bpc_type_id or 0)
    safe_runs = max(1, int(runs or 1))
    if tid <= 0:
        return {"ok": False, "items": [], "note": "无效蓝图 ID"}
    try:
        from services import bom_cost_engine

        fn = getattr(bom_cost_engine, "get_bpc_material_gaps", None)
        if not callable(fn):
            return {"ok": False, "items": [], "note": "后端尚未提供 get_bpc_material_gaps"}
        hangar_id = self._active_hangar_id()
        try:
            res = fn(tid, hangar_id=hangar_id, region_id=self._region_id(), runs=safe_runs)
        except TypeError:
            res = fn(tid, hangar_id, self._region_id(), safe_runs)
        if isinstance(res, dict):
            return res
        return {"ok": True, "items": list(res or [])}
    except Exception as exc:
        log.debug("读取 LP BPC 材料缺口失败 type_id=%s", tid, exc_info=True)
        return {"ok": False, "items": [], "note": f"读取失败：{exc}"}


def _load_favorite_lp_corps(self) -> list[str]:
    raw = _read_json(self._favorite_lp_corps_path())
    items = raw.get("corps") if isinstance(raw, dict) else []
    if not isinstance(items, list):
        return []
    return [str(x).strip() for x in items if str(x or "").strip()]


def _save_favorite_lp_corps(self) -> None:
    try:
        _atomic_write_json(self._favorite_lp_corps_path(), {"corps": list(self._favorite_lp_corps)})
    except Exception:
        log.debug("保存收藏 LP 军团列表失败", exc_info=True)


def toggleFavoriteLpCorp(self, corp_name: str) -> None:
    """收藏或取消收藏指定 LP 军团并落盘。"""
    name = str(corp_name or "").strip()
    if not name:
        return
    if name in self._favorite_lp_corps:
        self._favorite_lp_corps = [c for c in self._favorite_lp_corps if c != name]
    else:
        self._favorite_lp_corps = [*self._favorite_lp_corps, name]
    self._save_favorite_lp_corps()
    self.favoriteLpCorpsChanged.emit()
    self._apply_lp_memory_filter()
    self.lpChanged.emit()


def setLpFavOnly(self, enabled: bool) -> None:
    """切换「仅显示收藏军团」开关。"""
    flag = bool(enabled)
    if flag == self._lp_fav_only:
        return
    self._lp_fav_only = flag
    self.lpFavOnlyChanged.emit()
    self._apply_lp_memory_filter()
    self.lpChanged.emit()


def setLpSortBy(self, sort_by: str) -> None:
    """切换 LP 排序模式（'isk_per_lp' | 'liquidity'）。"""
    mode = "liquidity" if str(sort_by or "").strip().lower() == "liquidity" else "isk_per_lp"
    if mode == self._lp_sort_by:
        return
    self._lp_sort_by = mode
    self._apply_lp_memory_filter()
    self.lpChanged.emit()


def refreshAiAlerts(self) -> None:
    """0-Token 本地预警检测：调用 market_chain_service.compute_ai_alert_triggers，绝不调用 LLM。"""
    triggers: list[dict[str, Any]] = []
    summary = ""
    try:
        chain_svc = _mpb()._chain_service()
        fn = getattr(chain_svc, "compute_ai_alert_triggers", None)
        if callable(fn):
            hangar_id = self._active_hangar_id()
            try:
                res = fn(region_id=self._region_id(), hangar_id=hangar_id)
            except TypeError:
                res = fn(self._region_id(), hangar_id)
            if isinstance(res, dict):
                triggers = [x for x in list(res.get("triggers") or res.get("items") or []) if isinstance(x, dict)]
                summary = str(res.get("summary") or "")
            elif isinstance(res, list):
                triggers = [x for x in res if isinstance(x, dict)]
    except Exception:
        log.debug("本地 0-Token AI 预警计算失败", exc_info=True)
    if not summary:
        summary = f"{len(triggers)} 条异动/阈值预警" if triggers else "暂无异常预警"
    self._ai_alert_triggers = triggers
    self._ai_alert_summary = summary
    self.aiAlertsChanged.emit()
