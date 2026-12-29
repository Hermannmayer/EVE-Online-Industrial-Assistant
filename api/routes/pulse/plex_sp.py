"""PLEX 行情、SP 农场收益与持仓成本路由。"""

from __future__ import annotations

import json
import os
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.logger import log
from core.paths import data_dir

from .._i18n_text import language, text
from .schemas import (
    _DEFAULT_REGION_ID,
    _PLEX_REGION_ID,
    _PLEX_TYPE_ID,
    _PULSE_PLEX_CACHE,
    _SKILL_EXTRACTOR_TYPE_ID,
    _SKILL_INJECTOR_TYPE_ID,
    _build_candles_with_ma,
    _calc_tax_rates,
    _parse_float_opt,
    _parse_pos_float_opt,
    _pulse_cache_gen,
    _read_item_history,
)

router = APIRouter()


def _sp_holdings_path() -> str:
    """返回 PLEX / 脑抽 / 脑浆持仓成本 JSON 路径（模块级函数，便于测试 monkeypatch 隔离）。"""
    return os.path.join(data_dir(), "sp_holdings_cost.json")


def _load_sp_holdings_disk() -> dict[str, Any]:
    path = _sp_holdings_path()
    default = {
        "plexQty": 0,
        "plexCost": 0.0,
        "extQty": 0,
        "extCost": 0.0,
        "injQty": 0,
        "injCost": 0.0,
    }
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            return default
        return {
            "plexQty": max(0, int(_parse_float_opt(raw.get("plexQty")) or 0)),
            "plexCost": max(0.0, float(_parse_float_opt(raw.get("plexCost")) or 0.0)),
            "extQty": max(0, int(_parse_float_opt(raw.get("extQty")) or 0)),
            "extCost": max(0.0, float(_parse_float_opt(raw.get("extCost")) or 0.0)),
            "injQty": max(0, int(_parse_float_opt(raw.get("injQty")) or 0)),
            "injCost": max(0.0, float(_parse_float_opt(raw.get("injCost")) or 0.0)),
        }
    except Exception:
        log.warning("读取 sp_holdings_cost.json 失败 path=%s", path, exc_info=True)
        return default


def _save_sp_holdings_disk(holdings: dict[str, Any]) -> None:
    import tempfile

    path = _sp_holdings_path()
    parent_dir = os.path.dirname(path) or "."
    os.makedirs(parent_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=parent_dir, prefix=".sp_holdings_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(holdings, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _calc_price_percentiles(rows: list[dict[str, Any]], current_price: float | None = None) -> dict[str, float | None]:
    """根据日历史记录计算 90d/365d 分位与 365d 高低区间。"""
    vals: list[float] = []
    for r in rows:
        raw = r.get("average")
        if raw is None or raw == "":
            raw = r.get("close")
        try:
            fv = float(raw or 0.0)
        except (TypeError, ValueError):
            continue
        if fv > 0:
            vals.append(fv)
    if not vals:
        return {"pct_90d": None, "pct_365d": None, "low_365d": None, "high_365d": None}
    cur = float(current_price) if (current_price is not None and current_price > 0) else vals[-1]
    vals_365 = vals[-365:]
    vals_90 = vals[-90:]

    def _pct_rank(arr: list[float], target: float) -> float | None:
        if not arr:
            return None
        below_or_eq = sum(1 for v in arr if v <= target)
        return round(below_or_eq / len(arr) * 100.0, 1)

    return {
        "pct_90d": _pct_rank(vals_90, cur),
        "pct_365d": _pct_rank(vals_365, cur),
        "low_365d": round(min(vals_365), 2),
        "high_365d": round(max(vals_365), 2),
    }


def _build_sp_holdings_view(
    holdings: dict[str, Any],
    plex_price: float,
    ext_price: float,
    inj_price: float,
    sales_tax_pct: float,
) -> dict[str, Any]:
    tax_rate = max(0.0, float(sales_tax_pct)) / 100.0

    def _row(key: str, type_id: int, label: str, qty: int, cost: float, mkt: float) -> dict[str, Any]:
        pnl_unit = (mkt * (1.0 - tax_rate) - cost) if (mkt > 0 and cost > 0) else None
        pnl_total = (pnl_unit * qty) if (pnl_unit is not None and qty > 0) else None
        pnl_pct = (pnl_unit / cost * 100.0) if (pnl_unit is not None and cost > 0) else None
        return {
            "key": key,
            "type_id": type_id,
            "label": label,
            "qty": qty,
            "cost": round(cost, 2),
            "market_price": round(mkt, 2) if mkt > 0 else None,
            "pnl_unit": round(pnl_unit, 2) if pnl_unit is not None else None,
            "pnl_total": round(pnl_total, 2) if pnl_total is not None else None,
            "pnl_pct": round(pnl_pct, 2) if pnl_pct is not None else None,
        }

    rows = [
        _row("plex", _PLEX_TYPE_ID, "PLEX", int(holdings["plexQty"]), float(holdings["plexCost"]), plex_price),
        _row(
            "ext",
            _SKILL_EXTRACTOR_TYPE_ID,
            text("技能提取器", "Skill Extractor"),
            int(holdings["extQty"]),
            float(holdings["extCost"]),
            ext_price,
        ),
        _row(
            "inj",
            _SKILL_INJECTOR_TYPE_ID,
            text("大型技能注入器", "Large Skill Injector"),
            int(holdings["injQty"]),
            float(holdings["injCost"]),
            inj_price,
        ),
    ]
    total_pnl = sum(float(r["pnl_total"] or 0.0) for r in rows)
    has_active = any(r["pnl_total"] is not None for r in rows)
    return {
        **holdings,
        "rows": rows,
        "total_pnl": round(total_pnl, 2) if has_active else None,
        "sales_tax_pct": sales_tax_pct,
    }


@router.get("/plex")
def pulse_plex(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    days: int = Query(default=365, ge=7, le=365),
    remap_mode: str = Query(default="mapped"),
    implant_bonus: int = Query(default=4, ge=0, le=5),
    biology_level: int = Query(default=5, ge=0, le=5),
    sp_tier: str = Query(default="5to50m"),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
    monthly_plex: float = Query(default=500.0, ge=50.0, le=1000.0),
    use_accounting_tax: bool = Query(default=True),
    trade_mode: str = Query(default="sell_order"),
) -> dict[str, Any]:
    """返回 PLEX K 线、SP 训练档案、SP 成本表、1/3/5/10 账号收益曲线、90d/365d 分位线及持仓成本盈亏。"""
    rid = int(region_id)
    eff_mode = "dual_order" if str(trade_mode or "").strip().lower() == "dual_order" else "sell_order"
    eff_acc = int(accounting_level)
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(eff_acc, broker_level)
    plex_key = (
        f"{rid}|{int(days)}|{remap_mode}|{int(implant_bonus)}|{int(biology_level)}|"
        f"{sp_tier}|{eff_acc}|{int(broker_level)}|{eff_mode}|{float(monthly_plex):.4f}|{_pulse_cache_gen()}|{language()}"
    )
    cached_plex = _PULSE_PLEX_CACHE.get(plex_key)
    if isinstance(cached_plex, dict):
        return cached_plex

    baro: dict[str, Any] = {}
    try:
        from services.market.market_chain_service import get_economic_barometer, recompute_economic_barometer_in_memory

        raw_baro = get_economic_barometer(
            region_id=rid,
            days=max(365, int(days)),
            remap_mode=remap_mode,
            implant_bonus=int(implant_bonus),
            biology_level=int(biology_level),
            sp_tier=sp_tier,
            sales_tax_pct=sales_tax_pct,
            broker_fee_pct=broker_fee_pct,
            trade_mode=eff_mode,
            monthly_plex=float(monthly_plex),
        )
        if isinstance(raw_baro, dict) and raw_baro:
            if raw_baro.get("_raw_series"):
                baro = dict(
                    recompute_economic_barometer_in_memory(
                        raw_baro,
                        days=int(days),
                        remap_mode=remap_mode,
                        implant_bonus=int(implant_bonus),
                        biology_level=int(biology_level),
                        sp_tier=sp_tier,
                        sales_tax_pct=sales_tax_pct,
                        broker_fee_pct=broker_fee_pct,
                        trade_mode=eff_mode,
                        monthly_plex=float(monthly_plex),
                    )
                    or raw_baro
                )
            else:
                baro = dict(raw_baro)
    except Exception:
        log.warning("调用 get_economic_barometer 失败", exc_info=True)

    plex_rows, source = _read_item_history(_PLEX_TYPE_ID, _PLEX_REGION_ID, int(days))
    if not plex_rows:
        plex_rows, source = _read_item_history(_PLEX_TYPE_ID, rid, int(days))
    hist_days = max(365, int(days))
    injector_rows_full, _ = _read_item_history(_SKILL_INJECTOR_TYPE_ID, rid, hist_days)
    extractor_rows_full, _ = _read_item_history(_SKILL_EXTRACTOR_TYPE_ID, rid, hist_days)
    injector_rows = injector_rows_full[-int(days) :]
    extractor_rows = extractor_rows_full[-int(days) :]

    plex_price = float(_parse_pos_float_opt(baro.get("plex_price")) or 0.0)
    ext_price = float(_parse_pos_float_opt(baro.get("extractor_price")) or 0.0)
    inj_price = float(_parse_pos_float_opt(baro.get("injector_price")) or 0.0)
    ext_percentiles = _calc_price_percentiles(extractor_rows_full, ext_price or None)
    inj_percentiles = _calc_price_percentiles(injector_rows_full, inj_price or None)
    holdings_view = _build_sp_holdings_view(
        _load_sp_holdings_disk(),
        plex_price=plex_price,
        ext_price=ext_price,
        inj_price=inj_price,
        sales_tax_pct=sales_tax_pct,
    )

    tube_series = list(baro.get("brain_profit_bars") or [])
    mg_series = list(baro.get("brain_monthly_gross_series") or [])
    mn_series = list(baro.get("brain_monthly_net_series") or [])
    dates = list(baro.get("dates") or [])
    account_curves = {
        str(n): {
            "chars": n,
            "monthly_gross": [round(float(v) * n, 2) if v is not None else None for v in mg_series],
            "monthly_net": [round(float(v) * n, 2) if v is not None else None for v in mn_series],
        }
        for n in (1, 3, 5, 10)
    }

    plex_payload = {
        "type_id": _PLEX_TYPE_ID,
        "name": text("伊甸币 (PLEX)", "PLEX"),
        "source": source,
        "days": int(days),
        "use_accounting_tax": bool(use_accounting_tax),
        "accounting_level": eff_acc,
        "broker_level": int(broker_level),
        "sales_tax_pct": sales_tax_pct,
        "broker_fee_pct": broker_fee_pct,
        "plex_price": baro.get("plex_price"),
        "plex_chg_7d": baro.get("plex_chg_7d"),
        "extractor_price": baro.get("extractor_price"),
        "extractor_chg_7d": baro.get("extractor_chg_7d"),
        "injector_price": baro.get("injector_price"),
        "injector_chg_7d": baro.get("injector_chg_7d"),
        "brain_net_profit": baro.get("brain_net_profit"),
        "brain_margin_pct": baro.get("brain_margin_pct"),
        "omega_monthly_isk": baro.get("omega_monthly_isk"),
        "skill_farm_monthly_net": baro.get("skill_farm_monthly_net"),
        "single_slot_monthly_gross": baro.get("single_slot_monthly_gross"),
        "breakeven_plex_isk": baro.get("breakeven_plex_isk"),
        "breakeven_plex_500": baro.get("breakeven_plex_500"),
        "price_basis_text": baro.get("price_basis_text"),
        "percentiles": {
            "pct_90d": baro.get("plex_pct_90d"),
            "pct_365d": baro.get("plex_pct_365d"),
            "low_365d": baro.get("plex_low_365d"),
            "high_365d": baro.get("plex_high_365d"),
        },
        "extractor_percentiles": ext_percentiles,
        "injector_percentiles": inj_percentiles,
        "training_profile": baro.get("training_profile"),
        "sp_cost_table": list(baro.get("sp_cost_table") or []),
        "dates": dates,
        "plex_candles": list(baro.get("plex_candles") or _build_candles_with_ma(plex_rows)),
        "extractor_candles": _build_candles_with_ma(extractor_rows),
        "injector_candles": _build_candles_with_ma(injector_rows),
        "plex_series": list(baro.get("plex_series") or []),
        "brain_tube_series": tube_series,
        "account_curves": account_curves,
        "holdings": holdings_view,
        "history": plex_rows,
        "sp": {
            "injector_history": injector_rows,
            "extractor_history": extractor_rows,
        },
    }
    _PULSE_PLEX_CACHE.set(plex_key, plex_payload)
    return plex_payload


@router.post("/plex/holdings")
def save_plex_holdings(payload: dict[str, Any]) -> dict[str, Any]:
    """保存 PLEX / 技能提取器 / 技能注入器持仓成本，或从机库自动同步数量。"""
    current = _load_sp_holdings_disk()
    if bool(payload.get("sync_from_assets")):
        try:
            from services.storage import inventory_manager

            hangars = inventory_manager.get_hangars() or []
            counts = {_PLEX_TYPE_ID: 0, _SKILL_EXTRACTOR_TYPE_ID: 0, _SKILL_INJECTOR_TYPE_ID: 0}
            for hg in hangars:
                hid = int(hg.get("id") or 0)
                if hid <= 0:
                    continue
                for row in inventory_manager.get_inventory_rows(hid) or []:
                    tid = int(row.get("type_id") or 0)
                    if tid in counts:
                        counts[tid] += int(row.get("quantity") or 0)
            current["plexQty"] = counts[_PLEX_TYPE_ID]
            current["extQty"] = counts[_SKILL_EXTRACTOR_TYPE_ID]
            current["injQty"] = counts[_SKILL_INJECTOR_TYPE_ID]
        except Exception as exc:
            log.warning("从机库同步 PLEX/SP 持仓数量失败", exc_info=True)
            raise HTTPException(
                status_code=500,
                detail=text(f"从机库同步持仓失败：{exc}", f"Failed to sync holdings from hangars: {exc}"),
            ) from exc
    else:
        for qty_key in ("plexQty", "extQty", "injQty"):
            if qty_key in payload:
                current[qty_key] = max(0, int(_parse_float_opt(payload.get(qty_key)) or 0))
        for cost_key in ("plexCost", "extCost", "injCost"):
            if cost_key in payload:
                current[cost_key] = max(0.0, float(_parse_float_opt(payload.get(cost_key)) or 0.0))

    try:
        _save_sp_holdings_disk(current)
    except Exception as exc:
        log.warning("保存 sp_holdings_cost.json 失败", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=text(f"保存持仓成本失败：{exc}", f"Failed to save holding costs: {exc}"),
        ) from exc

    _PULSE_PLEX_CACHE.invalidate()
    return {"ok": True, "holdings": current}
