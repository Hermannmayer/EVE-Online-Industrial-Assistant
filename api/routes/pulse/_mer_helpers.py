"""MER 指标区间统计与规则诊断的私有 helper。"""

from __future__ import annotations

from typing import Any


def _range_stats_from_points(points: list[dict[str, Any]]) -> dict[str, Any]:
    """计算归一化序列区间统计（起止值、涨跌幅、最大回撤、样本点数）。"""
    vals = [float(p["value"]) for p in points if p.get("value") is not None]
    if not vals:
        return {"count": 0, "start": None, "end": None, "chg_pct": None, "max_drawdown_pct": None}
    start = vals[0]
    end = vals[-1]
    chg_pct = round((end / start - 1.0) * 100.0, 2) if start > 0 else None
    peak = vals[0]
    max_dd = 0.0
    for v in vals:
        if v > peak:
            peak = v
        if peak > 0:
            dd = (v / peak - 1.0) * 100.0
            if dd < max_dd:
                max_dd = dd
    return {
        "count": len(vals),
        "start": round(start, 2),
        "end": round(end, 2),
        "chg_pct": chg_pct,
        "max_drawdown_pct": round(max_dd, 2),
    }


def _mer_diagnosis(cards: list[dict[str, Any]], breadth: dict[str, Any]) -> list[dict[str, str]]:
    """把 5 张 MER 指数与市场广度压成 2–4 条规则推导结论（对齐 market_pulse_formatters._diagnosis）。"""
    out: list[dict[str, str]] = []
    by_key = {str(c.get("key") or ""): c for c in cards}
    cpi = by_key.get("cpi")
    mpi = by_key.get("mpi")
    pri = by_key.get("pri")
    if cpi and cpi.get("chg30") is not None:
        v = float(cpi["chg30"])
        if v >= 3.0:
            out.append(
                {
                    "text": f"CPI 近 30 日 {v:+.2f}%：消费品物价整体走强，库存成品可适当逢高分批挂卖。",
                    "tone": "positive",
                }
            )
        elif v <= -3.0:
            out.append(
                {"text": f"CPI 近 30 日 {v:+.2f}%：物价承压回调，成品挂单避免长时间高位排队。", "tone": "negative"}
            )
        else:
            out.append({"text": f"CPI 近 30 日 {v:+.2f}%：消费品价格区间震荡，整体通胀温和。", "tone": "neutral"})
    if mpi and cpi and mpi.get("chg30") is not None and cpi.get("chg30") is not None:
        diff = float(mpi["chg30"]) - float(cpi["chg30"])
        if diff >= 3.0:
            out.append(
                {
                    "text": f"矿价（MPI）较消费品（CPI）强 {diff:+.2f}pp：上游原料涨幅快于成品，制造毛利承压。",
                    "tone": "warning",
                }
            )
        elif diff <= -3.0:
            out.append(
                {
                    "text": f"矿价（MPI）较消费品（CPI）弱 {diff:+.2f}pp：原料成本相对走低，利好常规制造。",
                    "tone": "positive",
                }
            )
    if pri and pri.get("chg30") is not None:
        pv = float(pri["chg30"])
        out.append(
            {
                "text": f"产成品指数（PRI）近 30 日 {pv:+.2f}%：反映主要工业制成品景气度。",
                "tone": "positive" if pv > 0 else ("negative" if pv < 0 else "neutral"),
            }
        )
    adv = breadth.get("advancers")
    dec = breadth.get("decliners")
    if adv is not None and dec is not None:
        total = max(1, int(adv) + int(dec))
        ratio = int(adv) / total * 100.0
        tone = "positive" if ratio >= 55 else ("negative" if ratio <= 45 else "neutral")
        out.append(
            {
                "text": f"市场宽度：涨 {int(adv)} / 跌 {int(dec)} / 平 {int(breadth.get('unchanged') or 0)}（上涨占比 {ratio:.1f}%）。",
                "tone": tone,
            }
        )
    return out
