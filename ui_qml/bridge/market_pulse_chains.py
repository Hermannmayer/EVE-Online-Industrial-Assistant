"""市场大盘产业链、目录检索、明细抽屉与快捷操作委托模块。"""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtGui import QGuiApplication

from core.logger import log
from ui_qml.bridge.market_pulse_formatters import (
    _ALERT_SOURCE_LABELS,
    _CHAIN_DEPTH,
    _CHAIN_FALLBACK_LABELS,
    _CHAIN_FALLBACK_SUBTITLES,
    _DASH,
    _EMPTY_ADVICE,
    _MOVER_DISPLAY_CAP,
    _SERIES_TOKENS,
    _advice_view,
    _as_float,
    _chain_view,
    _chg_display_text,
    _chg_token,
    _contrast_color,
    _detail_note,
    _format_catalog_row,
    _format_chain_profit_summary,
    _int_text,
    _isk_compact,
    _num,
    _pct,
    _pp_text,
    _ratio,
    _short_date,
    _spread_fill_hex,
)


def _mpb() -> Any:
    from ui_qml.bridge import market_pulse_bridge as _m

    return _m


def selectChain(self, key: str) -> None:
    """选中某条产业链卡（合并信号发射，缓存命中单次原子刷新，未命中异步查询不卡主线程）。"""
    target = str(key or "")
    if not target or target == self._selected_chain_key:
        return
    self._selected_chain_key = target
    for card in self._dynamic_chains:
        card["selected"] = card.get("key") == target
    self._sync_selected_chain()
    # 缓存命中时先更新 _chain_catalog_rows 再发射信号，避免 QML 列表二次重绘
    gen = self._current_cache_gen()
    cache_key = (target, "", "product", int(self._region_id()))
    cached_val = self._catalog_search_cache.get(cache_key)
    if isinstance(cached_val, tuple) and len(cached_val) == 2 and cached_val[0] == gen:
        self._catalog_search_cache.pop(cache_key, None)
        self._catalog_search_cache[cache_key] = cached_val
        self._chain_catalog_query = ""
        self._chain_catalog_role = "product"
        self._catalog_search_seq += 1
        self._set_chain_catalog_rows(list(cached_val[1]))
        self.chainSelectionChanged.emit()
        self.chainCatalogChanged.emit()
        return
    self.chainSelectionChanged.emit()
    self._run_catalog_search("", "product", emit=True, async_on_miss=True)


def searchChainCatalog(self, query: str, role: str = "product") -> None:
    """搜索当前产业链的完整物品目录（优先调后端 search_chain_catalog，带 64 条 LRU 缓存与异步后台检索）。"""
    use_async = QGuiApplication.instance() is not None
    self._run_catalog_search(query, role, emit=True, async_on_miss=use_async)


def _set_chain_catalog_rows(self, rows: list[dict[str, Any]], *, emit: bool = False) -> None:
    self._chain_catalog_rows = list(rows)
    self._chain_catalog_model.set_items(self._chain_catalog_rows, key_field="typeId")
    if emit:
        self.chainCatalogChanged.emit()


def _store_catalog_cache(
    self, cache_key: tuple[str, str, str, int], formatted: list[dict[str, Any]], gen: int
) -> None:
    if len(self._catalog_search_cache) >= 64 and cache_key not in self._catalog_search_cache:
        oldest = next(iter(self._catalog_search_cache))
        self._catalog_search_cache.pop(oldest, None)
    self._catalog_search_cache[cache_key] = (gen, list(formatted))  # type: ignore[assignment]


def _on_catalog_search_done(
    self, seq: int, cache_key: object, formatted: list[dict[str, Any]], gen: int
) -> None:
    if isinstance(cache_key, tuple) and len(cache_key) == 4:
        self._store_catalog_cache(cache_key, formatted, int(gen))
    if int(seq) != self._catalog_search_seq:
        return
    self._set_chain_catalog_rows(list(formatted), emit=True)


def _run_catalog_search(
    self,
    query: str,
    role: str = "product",
    *,
    emit: bool = True,
    async_on_miss: bool = False,
) -> None:
    q = str(query or "").strip()
    r = str(role or "product").strip() or "product"
    self._chain_catalog_query = q
    self._chain_catalog_role = r
    self._catalog_search_seq += 1
    seq = self._catalog_search_seq
    gen = self._current_cache_gen()
    region_id = int(self._region_id())
    chain_key = str(self._selected_chain_key or "")
    cache_key = (chain_key, q, r, region_id)
    cached_val = self._catalog_search_cache.get(cache_key)
    if isinstance(cached_val, tuple) and len(cached_val) == 2 and cached_val[0] == gen:
        self._catalog_search_cache.pop(cache_key, None)
        self._catalog_search_cache[cache_key] = cached_val
        self._set_chain_catalog_rows(list(cached_val[1]), emit=emit)
        return

    if async_on_miss and QGuiApplication.instance() is not None:
        if self._chain_catalog_rows:
            self._set_chain_catalog_rows([], emit=emit)
        worker = _mpb()._CatalogSearchWorker(
            seq=seq,
            chain_key=chain_key,
            query=q,
            role=r,
            region_id=region_id,
            cache_gen=gen,
            fallback_components=list(self._chain_components),
            parent=self,
        )
        workers = getattr(self, "_catalog_workers", None)
        if workers is None:
            workers = []
            self._catalog_workers = workers
        workers.append(worker)

        def _cleanup_catalog_worker(w=worker) -> None:
            try:
                workers.remove(w)
            except ValueError:
                log.debug("目录搜索 worker 已从活动列表移除", exc_info=True)
            if getattr(self, "_catalog_worker", None) is w:
                self._catalog_worker = None
            w.deleteLater()

        worker.loaded_signal.connect(self._on_catalog_search_done)
        worker.finished.connect(_cleanup_catalog_worker)
        self._catalog_worker = worker
        worker.start()
        return

    raw_rows: list[dict[str, Any]] | None = None
    try:
        chain_svc = _mpb()._chain_service()
        fn = getattr(chain_svc, "search_chain_catalog", None)
        if callable(fn) and chain_key:
            try:
                raw_rows = list(
                    fn(
                        chain_key,
                        query=q,
                        role=r,
                        region_id=region_id,
                    )
                    or []
                )
            except TypeError:
                raw_rows = list(fn(chain_key, query=q, role=r) or [])
    except Exception:
        log.debug("search_chain_catalog 调用失败，退回内存过滤", exc_info=True)
        raw_rows = None
    if raw_rows is not None:
        formatted = [_format_catalog_row(item) for item in raw_rows]
    else:
        q_low = q.lower()
        filtered = [
            c
            for c in self._chain_components
            if (r in ("all", "") or str(c.get("role") or "") == r)
            and (not q_low or q_low in str(c.get("name") or "").lower() or q_low == str(c.get("typeId") or ""))
        ]
        formatted = [_format_catalog_row(item) for item in filtered]
    self._store_catalog_cache(cache_key, formatted, self._current_cache_gen())
    self._chain_catalog_rows = formatted
    if emit:
        self.dataChanged.emit()


def askAiChain(self, key: str) -> None:
    """请求 AI 解读某条产业链。"""
    card = next((c for c in self._dynamic_chains if c.get("key") == key), None)
    if not card:
        self.aiAskRequested.emit(f"请解读当前 EVE 市场 {key} 产业链走势与利润空间", "{}")
        return
    card_raw = card.get("raw") if isinstance(card.get("raw"), dict) else {}
    chain_movers = (
        card.get("topMovers")
        or card.get("top_movers")
        or card_raw.get("top_movers")
        or card_raw.get("topMovers")
        or (self._chain_top_movers if key == self._selected_chain_key else [])
    )
    ctx = json.dumps(
        {
            "kind": "chain",
            "key": key,
            "label": card.get("label"),
            "spread7d": card.get("spread7dText"),
            "topMovers": list(chain_movers)[:5],
        },
        ensure_ascii=False,
    )
    prompt = (
        f"请分析【{card.get('label', key)}】产业链近期原料与成品的剪刀差（7日 {card.get('spread7dText', _DASH)}），"
        "结合当前拉动 Top 5 给出排产/备料/出货建议。"
    )
    self.aiAskRequested.emit(prompt, ctx)


def askAiRange(self, fromIdx: int, toIdx: int, summaryJson: str) -> None:
    """请求 AI 解读拖拽框选的区间行情。"""
    try:
        summary = json.loads(summaryJson) if summaryJson else {}
    except Exception:
        summary = {}
    label = summary.get("label") or self._selected_chain_key or "当前序列"
    from_l = summary.get("fromLabel", str(fromIdx))
    to_l = summary.get("toLabel", str(toIdx))
    pct = summary.get("pctChg")
    dd = summary.get("maxDrawdown")
    pct_txt = f"{pct:+.2f}%" if isinstance(pct, (int, float)) else _DASH
    dd_txt = f"{dd:+.2f}%" if isinstance(dd, (int, float)) else _DASH
    prompt = (
        f"请解读【{label}】在区间 {from_l} → {to_l} 的行情变化"
        f"（涨跌 {pct_txt}，最大回撤 {dd_txt}），可能原因及后续操作建议。"
    )
    self.aiAskRequested.emit(prompt, str(summaryJson or "{}"))


def askAiMover(self, typeId: int, name: str) -> None:
    """请求 AI 解读单个物品异动与挂单策略。"""
    ctx = json.dumps({"kind": "item", "typeId": int(typeId), "name": str(name)}, ensure_ascii=False)
    prompt = f"请分析 EVE 物品【{name}】（type_id={typeId}）近期价格波动、流动性与挂单/制造建议。"
    self.aiAskRequested.emit(prompt, ctx)


def openItemById(self, typeId: int, name: str) -> None:
    """直接按 typeId + 名称打开右侧详情抽屉（供 Top 5 / 预警 / filteredMovers 调用）。"""
    if int(typeId) > 0:
        self._open_detail(int(typeId), str(name or typeId))


def _apply_chains(self, raw_chains: list[dict]) -> None:
    self._dynamic_chains_raw = list(raw_chains or [])
    cards: list[dict] = []
    for idx, raw in enumerate(self._dynamic_chains_raw):
        key = str(raw.get("key") or f"chain_{idx}")
        label = str(raw.get("name") or raw.get("label") or _CHAIN_FALLBACK_LABELS.get(key) or key)
        raw_sub = str(raw.get("subtitle") or "")
        if not raw_sub or any(tok in raw_sub for tok in ("Ships (", "T2 Ships &", "Faction Ships &")):
            subtitle = _CHAIN_FALLBACK_SUBTITLES.get(key, raw_sub)
        else:
            subtitle = raw_sub
        base_token = _SERIES_TOKENS[idx % len(_SERIES_TOKENS)]
        color_hex = _contrast_color(str(raw.get("color") or base_token))
        spread_7d = _as_float(raw.get("spread_7d") if "spread_7d" in raw else raw.get("spread7d"))
        member_count = int(
            _as_float(raw.get("member_count") if "member_count" in raw else raw.get("memberCount")) or 0
        )
        prod_chg_7 = raw.get("product_chg_7d") if "product_chg_7d" in raw else raw.get("output_chg7")
        cost_chg_7 = raw.get("cost_chg_7d") if "cost_chg_7d" in raw else raw.get("input_chg7")
        daily_turn = _as_float(
            raw.get("daily_isk_turnover") if "daily_isk_turnover" in raw else raw.get("turnover")
        )
        profit_summary = _format_chain_profit_summary(prod_chg_7, cost_chg_7, spread_7d)
        cards.append(
            {
                "key": key,
                "label": label,
                "subtitle": subtitle,
                "color": color_hex,
                "memberCount": member_count,
                "spread7d": spread_7d,
                "spread7dText": _pct(spread_7d),
                "spread7dToken": _chg_token(spread_7d),
                "spreadPosColor": _spread_fill_hex(_contrast_color("ACCENT_GREEN")),
                "spreadNegColor": _spread_fill_hex(_contrast_color("ACCENT_RED")),
                "outputChg7Text": _pct(prod_chg_7),
                "inputChg7Text": _pct(cost_chg_7),
                "chainProfitSummary": profit_summary,
                "profitSummary": profit_summary,
                "turnoverText": _isk_compact(daily_turn) if daily_turn else "",
                "valueText": str(raw.get("value_text") or _pct(spread_7d)),
                "selected": False,
                "raw": raw,
            }
        )
    self._dynamic_chains = cards
    if self._selected_chain_key not in {c["key"] for c in cards}:
        self._selected_chain_key = cards[0]["key"] if cards else ""
    for c in self._dynamic_chains:
        c["selected"] = c["key"] == self._selected_chain_key
    self._sync_selected_chain()
    self.searchChainCatalog("", "product")


def _sync_selected_chain(self) -> None:
    card = next((c for c in self._dynamic_chains if c["key"] == self._selected_chain_key), None)
    if not card:
        self._chain_chart_series = []
        self._chain_x_labels = []
        self._chain_volume_bars = []
        self._chain_daily_bars = []
        self._chain_components = []
        self._chain_top_movers = []
        return
    raw = card.get("raw") or {}
    days = self._range_days
    raw_series = list(raw.get("series") or [])
    if not raw_series:
        raw_dates = list(raw.get("dates") or [])
        prod_seq = list(raw.get("product_series") or [])
        cost_seq = list(raw.get("cost_series") or [])
        if raw_dates and prod_seq:
            prod_pts = [
                {"date": d, "y": float(v)} for d, v in zip(raw_dates, prod_seq, strict=False) if v is not None
            ]
            raw_series.append({"label": "成品指数", "color": "ACCENT_CYAN", "points": prod_pts})
        if raw_dates and cost_seq:
            cost_pts = [
                {"date": d, "y": float(v)} for d, v in zip(raw_dates, cost_seq, strict=False) if v is not None
            ]
            raw_series.append({"label": "原料成本", "color": "ACCENT_ORANGE", "points": cost_pts})
    series_out: list[dict] = []
    x_labels: list[str] = []
    longest = 0
    for s_idx, s in enumerate(raw_series):
        pts = list(s.get("points") or [])
        if days and len(pts) > days:
            pts = pts[-days:]
        norm_pts = [
            {"x": i, "y": float(_as_float(p.get("y") if "y" in p else p.get("value")) or 0.0)}
            for i, p in enumerate(pts)
        ]
        tok = str(s.get("color") or s.get("token") or _SERIES_TOKENS[s_idx % len(_SERIES_TOKENS)])
        series_out.append(
            {
                "label": str(s.get("label") or f"序列 {s_idx + 1}"),
                "color": _contrast_color(tok),
                "points": norm_pts,
                "note": str(s.get("note") or ""),
            }
        )
        if len(pts) > longest:
            longest = len(pts)
            x_labels = [_short_date(str(p.get("date") or p.get("label") or "")) for p in pts]
    vol_bars = list(raw.get("volume_bars") or raw.get("volumeBars") or raw.get("turnover_series") or [])
    if days and len(vol_bars) > days:
        vol_bars = vol_bars[-days:]
    daily_raw = list(raw.get("daily_bars") or raw.get("dailyBars") or raw.get("daily_chg_series") or [])
    if daily_raw:
        if days and len(daily_raw) > days:
            daily_raw = daily_raw[-days:]
        daily_bars = [float(_as_float(v) or 0.0) for v in daily_raw]
    elif series_out and series_out[0]["points"]:
        pts0 = series_out[0]["points"]
        daily_bars = [0.0]
        for i in range(1, len(pts0)):
            prev = float(pts0[i - 1]["y"])
            curr = float(pts0[i]["y"])
            daily_bars.append(((curr / prev - 1.0) * 100.0) if prev else 0.0)
    else:
        daily_bars = []
    self._chain_chart_series = series_out
    self._chain_x_labels = x_labels
    self._chain_volume_bars = [float(_as_float(v) or 0.0) for v in vol_bars]
    self._chain_daily_bars = daily_bars
    comps_raw = list(raw.get("components") or raw.get("members") or raw.get("top_movers") or [])
    self._chain_components = [_format_catalog_row(c) for c in comps_raw[:30]]
    movers_raw = list(raw.get("top_movers") or raw.get("topMovers") or [])
    self._chain_top_movers = [
        {
            "typeId": int(_as_float(m.get("typeId") or m.get("type_id")) or 0),
            "name": str(m.get("name") or ""),
            "role": str(m.get("role") or "product"),
            "roleLabel": "原料" if str(m.get("role") or "") == "material" else "成品",
            "roleToken": "ACCENT_YELLOW" if str(m.get("role") or "") == "material" else "ACCENT_CYAN",
            "chgText": _pct(
                m.get("chg_7d") if "chg_7d" in m else (m.get("chg") if "chg" in m else m.get("chg_pct"))
            ),
            "chgToken": _chg_token(
                m.get("chg_7d") if "chg_7d" in m else (m.get("chg") if "chg" in m else m.get("chg_pct"))
            ),
            "contribText": _pp_text(_as_float(m.get("contribution") if "contribution" in m else m.get("contrib"))),
            "contribToken": _chg_token(m.get("contribution") if "contribution" in m else m.get("contrib")),
        }
        for m in movers_raw[:5]
    ]


def _apply_filtered_movers(self, raw: dict[str, Any]) -> None:
    def _fmt_list(items: list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in (items or [])[:_MOVER_DISPLAY_CAP]:
            if not isinstance(m, dict):
                continue
            chg_v = m.get("chg") if "chg" in m else m.get("chg_pct")
            daily_isk = (
                m.get("daily_isk")
                if "daily_isk" in m
                else (m.get("dailyIsk") if "dailyIsk" in m else m.get("turnover"))
            )
            spread_v = (
                m.get("net_spread_pct")
                if "net_spread_pct" in m
                else (m.get("spread_pct") if "spread_pct" in m else m.get("spreadPct"))
            )
            vol_ratio_v = m.get("volume_ratio") if "volume_ratio" in m else m.get("ratio")
            price_v = m.get("price")
            out.append(
                {
                    "typeId": int(_as_float(m.get("typeId") or m.get("type_id")) or 0),
                    "name": str(m.get("name") or ""),
                    "priceText": _num(price_v),
                    "priceVal": float(_as_float(price_v) or 0.0),
                    "chgText": _chg_display_text(chg_v),
                    "chgVal": float(_as_float(chg_v) or 0.0),
                    "chgToken": _chg_token(chg_v),
                    "dailyIskText": str(m.get("dailyIskText") or _isk_compact(daily_isk)),
                    "dailyIskVal": float(_as_float(daily_isk) or 0.0),
                    "volumeText": _int_text(m.get("volume")),
                    "ratioText": _ratio(vol_ratio_v),
                    "volRatio": float(_as_float(vol_ratio_v) or 0.0),
                    "spreadText": _pct(spread_v),
                    "spreadVal": float(_as_float(spread_v) or 0.0),
                    "signalNote": str(m.get("signalNote") or m.get("signal_note") or m.get("note") or ""),
                }
            )
        return out

    self._filtered_movers = {
        "gainers": _fmt_list(list(raw.get("gainers") or [])),
        "losers": _fmt_list(list(raw.get("losers") or [])),
        "spread_expanders": _fmt_list(list(raw.get("spread_expanders") or raw.get("spreadExpanders") or [])),
        "pullback_materials": _fmt_list(list(raw.get("pullback_materials") or raw.get("pullbackMaterials") or [])),
        "volume_spikes": _fmt_list(list(raw.get("volume_spikes") or raw.get("volumeSpikes") or [])),
        "net_spread_ops": _fmt_list(list(raw.get("net_spread_ops") or raw.get("netSpreadOps") or [])),
    }


def _apply_affected_alerts(self, raw: list[dict]) -> None:
    out: list[dict] = []
    for a in (raw or [])[:_MOVER_DISPLAY_CAP]:
        raw_source = str(a.get("source") or "")
        source_label = _ALERT_SOURCE_LABELS.get(raw_source, "") or str(
            a.get("plan_name") or raw_source or "产线/机库"
        )
        chg_v = a.get("chg_pct") if "chg_pct" in a else (a.get("chg") if "chg" in a else a.get("chg_7d"))
        chg_num = _as_float(chg_v)
        chg_text = _DASH if chg_num is None else f"{chg_num:+.1f}%"
        impact_val = _as_float(a.get("impact_isk") if "impact_isk" in a else a.get("impact"))
        if impact_val is not None:
            sign = "+" if impact_val > 0 else ""
            impact_text = f"{sign}{_isk_compact(impact_val)} ISK"
        else:
            impact_text = str(a.get("impact") or a.get("note") or _DASH)
        out.append(
            {
                "typeId": int(_as_float(a.get("typeId") or a.get("type_id")) or 0),
                "name": str(a.get("name") or ""),
                "source": raw_source,
                "sourceLabel": source_label,
                "sourceText": source_label,
                "chgText": chg_text,
                "chgToken": _chg_token(chg_v),
                "impactText": impact_text,
                "impactToken": _chg_token(impact_val if impact_val is not None else chg_v),
            }
        )
    self._affected_alerts = out


def _apply_plan_cost_impacts(self, raw: list[dict]) -> None:
    def _signed_isk(val: float | None) -> str:
        if val is None:
            return _DASH
        sign = "+" if val > 0 else ""
        return f"{sign}{_isk_compact(val)} ISK"

    out: list[dict[str, Any]] = []
    for p in (raw or [])[:_MOVER_DISPLAY_CAP]:
        if not isinstance(p, dict):
            continue
        runs_val = _as_float(p.get("runs"))
        bom_delta = _as_float(p.get("bom_delta_isk") if "bom_delta_isk" in p else p.get("bomDeltaIsk"))
        bom_delta_pct = _as_float(p.get("bom_delta_pct") if "bom_delta_pct" in p else p.get("bomDeltaPct"))
        prod_delta = _as_float(p.get("product_delta_isk") if "product_delta_isk" in p else p.get("productDeltaIsk"))
        net_impact = _as_float(p.get("net_impact_isk") if "net_impact_isk" in p else p.get("netImpactIsk"))
        top_chg = _as_float(
            p.get("top_driver_chg_7d")
            if "top_driver_chg_7d" in p
            else (p.get("top_driver_chg_pct") if "top_driver_chg_pct" in p else p.get("topDriverChgPct"))
        )
        top_delta = _as_float(
            p.get("top_driver_delta_isk") if "top_driver_delta_isk" in p else p.get("topDriverDeltaIsk")
        )
        # 成本上涨是利空（红），成本下降是利好（绿）
        bom_token = (
            "TEXT_SECONDARY"
            if bom_delta is None or bom_delta == 0
            else ("ACCENT_RED" if bom_delta > 0 else "ACCENT_GREEN")
        )
        out.append(
            {
                "planName": str(
                    p.get("product_name") or p.get("plan_name") or p.get("planName") or p.get("name") or _DASH
                ),
                "productTypeId": int(_as_float(p.get("product_type_id") or p.get("productTypeId")) or 0),
                "runsText": str(p.get("runsText") or (f"{int(runs_val):,} 批" if runs_val is not None else _DASH)),
                "bomDeltaText": str(p.get("bomDeltaText") or _signed_isk(bom_delta)),
                "bomDeltaToken": str(p.get("bomDeltaToken") or bom_token),
                "bomDeltaPctText": str(
                    p.get("bomDeltaPctText") or (_DASH if bom_delta_pct is None else f"{bom_delta_pct:+.1f}%")
                ),
                "productDeltaText": str(p.get("productDeltaText") or _signed_isk(prod_delta)),
                "productDeltaToken": str(p.get("productDeltaToken") or _chg_token(prod_delta)),
                "netImpactText": str(p.get("netImpactText") or _signed_isk(net_impact)),
                "netImpactToken": str(p.get("netImpactToken") or _chg_token(net_impact)),
                "topDriverName": str(p.get("top_driver_name") or p.get("topDriverName") or _DASH),
                "topDriverTypeId": int(_as_float(p.get("top_driver_type_id") or p.get("topDriverTypeId")) or 0),
                "topDriverChgText": str(
                    p.get("topDriverChgText") or (_DASH if top_chg is None else f"{top_chg:+.1f}%")
                ),
                "topDriverChgToken": str(p.get("topDriverChgToken") or _chg_token(top_chg)),
                "topDriverDeltaText": str(p.get("topDriverDeltaText") or _signed_isk(top_delta)),
            }
        )
    self._plan_cost_impacts = out


def _open_detail(self, type_id: int, name: str) -> None:
    """抽屉的唯一装配路径（成员行 / 异动行共用）。

    先把抽屉开出来并立刻 `detailChanged`（读得慢也知道点到了），再读传导链与建议。
    """
    self._detail_open = True
    self._detail_title = str(name)
    self._detail_type_id = int(type_id or 0)
    self._detail_status = "正在读本地数据…"
    self._detail_rows = []
    self._detail_ref_lines = []
    self._advice = dict(_EMPTY_ADVICE)
    self.detailRefLinesChanged.emit()
    self.detailChanged.emit()

    raw = self._safe(
        "读取 BOM 传导链",
        lambda: list(
            _mpb()._chain_service().get_transmission_chain(type_id, depth=_CHAIN_DEPTH, region_id=self._region_id())
        ),
        [],
    )
    self._detail_rows = [_chain_view(row_) for row_ in raw]
    self._detail_status = _detail_note(raw)
    self._advice = self._load_advice(type_id)
    self._detail_ref_lines = self._load_industrial_anchors(type_id)
    self.detailRefLinesChanged.emit()
    # 走势图与传导链共用同一个抽屉：点开任意物品行都要能看「它自己」的价格曲线
    self._load_item_history(type_id, name)
    self.detailChanged.emit()


def copyName(self, section: str, row: int) -> None:
    """右键「复制名称」：把这一行的物品名写进剪贴板。"""
    data = self._row_of(section, row)
    if data is None:
        return
    name = str(data.get("name") or "")
    if not name:
        # 不拿空串覆盖剪贴板（同 `manufacturable_items_bridge.copyBlueprintName` 的口径）
        self._set_action_status("这一行没有名称可复制")
        return
    QGuiApplication.clipboard().setText(name)
    self._set_action_status(f"已复制名称: {name}")


def _insert_watchlist_item(self, type_id: int, name: str) -> None:
    tid = int(type_id or 0)
    label = str(name or tid)
    if tid <= 0:
        return
    try:
        wm = _mpb()._watchlist_service()
        add_fn = getattr(wm, "add_item", None) or getattr(wm, "add_to_watchlist", None)
        if not callable(add_fn):
            raise RuntimeError("watchlist_manager 缺少添加关注接口")
        try:
            new_id = int(add_fn(tid, region_id=self._region_id()) or 0)
        except TypeError:
            new_id = int(add_fn(tid) or 0)
    except Exception as ex:
        # 吞的是 user.db 写失败（被写锁住 / 表还没建）与 market_prices 读失败：
        # 右键动作必须让用户知道成没成，不能静默失败
        log.exception("加入关注列表失败 type_id=%s", tid)
        self._set_action_status(f"加入关注列表失败：{ex}")
        return
    if new_id > 0:
        self._refresh_watched_ids(emit=False)
        if self._watched_ids is not None and tid not in self._watched_ids:
            self._watched_ids.append(tid)
        self.watchlistChanged.emit()
        self._set_action_status(f"已加入关注列表：{label}")
    else:
        self._set_action_status(f"加入关注列表失败：「{label}」没有写进关注表")


def addToWatchlistById(self, type_id: int, name: str = "") -> None:
    """按 type_id 与可选名称加入关注列表，并同步 watchedIds。"""
    self._insert_watchlist_item(int(type_id or 0), str(name or type_id or ""))


def addToWatchlist(self, section_or_type_id: str | int, row: int | None = None) -> None:
    """加入关注列表：支持 `(typeId)` 或右键 `(section, row)` 两种调用签名。

    物品已经关注过时服务返回已存在的行 id（同样是成功），所以只有 id ≤ 0 才算失败。
    """
    if row is None:
        type_id = int(section_or_type_id or 0)
        name = str(type_id)
        if type_id <= 0:
            return
    else:
        data = self._row_of(str(section_or_type_id), int(row))
        if data is None:
            return
        type_id = int(data.get("typeId") or 0)
        name = str(data.get("name") or type_id)
    self._insert_watchlist_item(type_id, name)


def addToPlan(self, section: str, row: int) -> None:
    """右键「加入制造列表」：先确认这一行**是产物**，再落一条计划。

    成员表里的矿物（如三钛合金）不是产物 —— 服务侧没有它的制造蓝图，
    插进制造列表只会得到一条永远开不了工的计划。所以先查蓝图仓储，
    没有蓝图就把原因写进状态栏；落库失败（`insert_plan` 抛错）同样如实回报。
    """
    data = self._row_of(section, row)
    if data is None:
        return
    type_id = int(data.get("typeId") or 0)
    name = str(data.get("name") or type_id)
    try:
        blueprint = _mpb()._blueprint_repo().get_blueprint_for_product(type_id)
    except Exception as ex:
        # 吞的是蓝图库读失败（blueprint.db 打不开 / 表还没建）—— 报原因，不当作成功
        log.exception("查询制造蓝图失败 type_id=%s", type_id)
        self._set_action_status(f"加入制造列表失败：{ex}")
        return
    if blueprint is None:
        self._set_action_status(f"「{name}」不是制造产物（没有制造蓝图），不能加入制造列表")
        return
    try:
        _mpb()._add_to_plan(type_id, name)
    except Exception as ex:
        log.exception("加入制造列表失败 type_id=%s", type_id)
        self._set_action_status(f"加入制造列表失败：{ex}")
        return
    self._set_action_status(f"已加入制造列表：{name}（默认 1 批 × 1 并行，参数可在制造页调整）")


def toggleWatchlistById(self, type_id: int, name: str = "") -> bool:
    """一键切换关注状态（已关注则取消关注，未关注则加入关注，同步 watchedIds）。"""
    tid = int(type_id or 0)
    label = str(name or tid)
    if tid <= 0:
        return False
    try:
        wm = _mpb()._watchlist_service()
        rows = list(wm.get_watchlist() or []) if hasattr(wm, "get_watchlist") else []
        existing = [
            r
            for r in rows
            if int(r.get("type_id") or 0) == tid
            and int(r.get("region_id") or self._region_id()) == self._region_id()
        ]
        if not existing:
            existing = [r for r in rows if int(r.get("type_id") or 0) == tid]
        if existing:
            remove_fn = getattr(wm, "remove_from_watchlist", None) or getattr(wm, "remove_item", None)
            if not callable(remove_fn):
                raise RuntimeError("watchlist_manager 缺少移除关注接口")
            for row in existing:
                rid = int(row.get("id") or 0)
                if rid > 0:
                    remove_fn(rid)
            self._refresh_watched_ids(emit=False)
            if self._watched_ids is not None:
                self._watched_ids = [x for x in self._watched_ids if x != tid]
            self.watchlistChanged.emit()
            self._set_action_status(f"已取消关注：{label}")
            return True
        self._insert_watchlist_item(tid, label)
        return True
    except Exception as ex:
        log.exception("切换关注状态失败 type_id=%s", tid)
        self._set_action_status(f"切换关注状态失败：{ex}")
        return False


def addToPlanById(self, type_id: int, name: str = "") -> bool:
    """一键将该物品加入制造计划列表（复用现有蓝图校验与 _add_to_plan 逻辑）。"""
    tid = int(type_id or 0)
    label = str(name or tid)
    if tid <= 0:
        return False
    try:
        blueprint = _mpb()._blueprint_repo().get_blueprint_for_product(tid)
    except Exception as ex:
        log.exception("查询制造蓝图失败 type_id=%s", tid)
        self._set_action_status(f"加入制造列表失败：{ex}")
        return False
    if blueprint is None:
        self._set_action_status(f"「{label}」不是制造产物（没有制造蓝图），不能加入制造列表")
        return False
    try:
        _mpb()._add_to_plan(tid, label)
    except Exception as ex:
        log.exception("加入制造列表失败 type_id=%s", tid)
        self._set_action_status(f"加入制造列表失败：{ex}")
        return False
    self._set_action_status(f"已加入制造列表：{label}（默认 1 批 × 1 并行，参数可在制造页调整）")
    return True


def _load_advice(self, type_id: int) -> dict:
    """取该物品的挂单/卖单建议（带大盘方向修正）。

    `trend_30d` 用 **CPI 的近 30 天涨跌** —— 它就是「成品端在涨还是跌」，与诊断条同源；
    没有 CPI 数据就给 `None`（服务侧会跳过那句大盘话术）。
    """
    trend: float | None = None
    for card in self._cards:
        if card["key"] == "cpi":
            trend = _as_float(card.get("chg30"))
    raw = self._safe(
        "读取交易建议",
        lambda: dict(_mpb()._advice_service().get_trade_advice(type_id, self._region_id(), trend_30d=trend)),
        {},
    )
    return _advice_view(raw or {})


def closeDetail(self) -> None:
    """关抽屉。"""
    if not self._detail_open:
        return
    self._detail_open = False
    self._detail_type_id = 0
    self._detail_rows = []
    self._detail_status = ""
    self._advice = dict(_EMPTY_ADVICE)
    self.detailChanged.emit()


def refreshChains(self) -> None:
    """快速刷新产业链物化缓存（只跑 `refresh_chain_daily`，不触碰 74 万行 MER 5 指数重算）。"""
    if self._chain_busy:
        return
    self._chain_busy = True
    self._status_text = "正在刷新产业链物化缓存…"
    self.refreshStateChanged.emit()

    from ui_qml.workers.trade_workers import spawn

    worker = _mpb().ChainRefreshWorker(self._region_id(), barometer_days=self._barometer_days)
    self._chain_worker = worker
    worker.chains_ready_signal.connect(self._on_chains_ready)
    worker.barometer_ready_signal.connect(self._on_barometer_ready)
    worker.finished_signal.connect(self._on_chains_refreshed)
    worker.failed_signal.connect(self._on_chains_failed)
    spawn(worker)


def _on_chains_ready(self, chains: object) -> None:
    """`IndexRefreshWorker` / `ChainRefreshWorker` 算完产业链日线后立即刷新 UI。"""
    if isinstance(chains, list) and chains:
        self._apply_chains(chains)
        self.dataChanged.emit()


def _on_chains_refreshed(self) -> None:
    self._chain_busy = False
    self._chain_worker = None
    self._status_text = "就绪"
    self.refreshStateChanged.emit()


def _on_chains_failed(self, message: str) -> None:
    self._chain_busy = False
    self._chain_worker = None
    self._status_text = f"刷新产业链失败：{message}"
    self.refreshStateChanged.emit()


def _load_industrial_anchors(self, type_id: int) -> list[dict[str, Any]]:
    tid = int(type_id or 0)
    if tid <= 0:
        return []
    try:
        chain_svc = _mpb()._chain_service()
        fn = getattr(chain_svc, "get_item_industrial_anchors", None)
        if not callable(fn):
            return []
        hangar_id = self._active_hangar_id()
        try:
            res = fn(tid, region_id=self._region_id(), hangar_id=hangar_id)
        except TypeError:
            res = fn(tid, self._region_id(), hangar_id)
        if isinstance(res, list):
            return [x for x in res if isinstance(x, dict)]
        if isinstance(res, dict):
            lines = res.get("ref_lines") or res.get("refLines") or []
            return [x for x in lines if isinstance(x, dict)]
    except Exception:
        log.debug("读取工业成本/持仓锚点失败 type_id=%s", tid, exc_info=True)
    return []


def _resolve_item_name(self, type_id: int) -> str:
    tid = int(type_id or 0)
    if tid <= 0:
        return ""
    for collection in (
        self._lp_full_rows,
        self._chain_catalog_rows,
        self._chain_components,
        self._qualified,
        self._market,
        self._members,
    ):
        for row in collection or []:
            if not isinstance(row, dict):
                continue
            rtid = int(_as_float(row.get("typeId") or row.get("type_id")) or 0)
            if rtid == tid:
                name = str(row.get("name") or row.get("itemName") or row.get("item_name") or "").strip()
                if name:
                    return name
    try:
        from core.container import get_container

        db = get_container().db
        getter = getattr(db, "get_item_name", None)
        if callable(getter):
            name = str(getter(tid) or "").strip()
            if name:
                return name
    except Exception:
        log.debug("读取物品名称失败: type_id=%s", tid, exc_info=True)
    return str(tid)


def copyMultibuyById(self, type_id: int, qty: int = 1) -> str:
    """按 type_id 生成 EVE 多重购买文本（`<名称> <数量>`）并写入剪贴板。"""
    tid = int(type_id or 0)
    if tid <= 0:
        return ""
    safe_qty = max(1, int(qty or 1))
    name = self._resolve_item_name(tid)
    text = f"{name} {safe_qty}"
    cb = QGuiApplication.clipboard()
    if cb is not None:
        cb.setText(text)
    self._set_action_status(f"已复制 Multibuy：{text}")
    return text


def copyMultibuyText(self, text: str) -> str:
    """将多行 EVE 多重购买文本写入剪贴板并提示用户。"""
    clean = str(text or "").strip()
    if not clean:
        self._set_action_status("没有可复制的 Multibuy 内容")
        return ""
    cb = QGuiApplication.clipboard()
    if cb is not None:
        cb.setText(clean)
    line_count = len([ln for ln in clean.splitlines() if ln.strip()])
    self._set_action_status(f"已复制 Multibuy（{line_count} 行）")
    return clean
