"""AI 研判卡片的标的校验、预警线填充与方向/风险兜底规则。"""

from __future__ import annotations

from typing import Any

_VALID_BRIEF_DIRECTIONS = frozenset({"long", "short", "neutral", "arb"})


_VALID_BRIEF_HORIZONS = frozenset({"1d", "7d", "30d"})


_VALID_BRIEF_RISK_LEVELS = frozenset({"low", "med", "high"})


def _safe_pos_float(val: Any) -> float:
    import math

    try:
        f = float(val or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return f if (math.isfinite(f) and f > 0.0) else 0.0


def _build_cand_lookup(snapshot: dict[str, Any] | None) -> dict[int, dict[str, Any]]:
    """从快照构建 typeId -> 元数据字典（候选池 + 关注 + 持仓 + 产业链 + LP）。"""
    out: dict[int, dict[str, Any]] = {}
    if not isinstance(snapshot, dict):
        return out

    def _merge(tid_raw: Any, src: dict[str, Any], name_keys: tuple[str, ...] = ("name", "itemName")) -> None:
        try:
            tid = int(tid_raw or 0)
        except (TypeError, ValueError):
            return
        if tid <= 0:
            return
        rec = out.setdefault(
            tid,
            {
                "typeId": tid,
                "name": "",
                "sell_price": 0.0,
                "buy_price": 0.0,
                "has_blueprint": False,
                "buy_threshold": 0.0,
                "sell_threshold": 0.0,
            },
        )
        if not rec["name"]:
            for nk in name_keys:
                nv = str(src.get(nk) or "").strip()
                if nv:
                    rec["name"] = nv
                    break
        sp = _safe_pos_float(src.get("sell_price") or src.get("unit_price"))
        if sp > 0 and rec["sell_price"] <= 0:
            rec["sell_price"] = sp
        bp = _safe_pos_float(src.get("buy_price"))
        if bp > 0 and rec["buy_price"] <= 0:
            rec["buy_price"] = bp
        if src.get("has_blueprint"):
            rec["has_blueprint"] = True
        bt = _safe_pos_float(src.get("buy_threshold") or src.get("_buy_threshold"))
        if bt > 0 and rec["buy_threshold"] <= 0:
            rec["buy_threshold"] = bt
        st = _safe_pos_float(src.get("sell_threshold") or src.get("_sell_threshold"))
        if st > 0 and rec["sell_threshold"] <= 0:
            rec["sell_threshold"] = st

    for item in snapshot.get("candidates") or []:
        if isinstance(item, dict):
            _merge(item.get("typeId") or item.get("type_id"), item)
    for item in snapshot.get("watchlist") or []:
        if isinstance(item, dict):
            _merge(item.get("typeId") or item.get("type_id"), item)
    for item in snapshot.get("holdings_top") or []:
        if isinstance(item, dict):
            _merge(item.get("typeId") or item.get("type_id"), item)
    for ch in snapshot.get("chains") or []:
        if isinstance(ch, dict):
            for mv in ch.get("top_movers") or []:
                if isinstance(mv, dict):
                    _merge(mv.get("typeId") or mv.get("type_id"), mv)
    for lp in snapshot.get("lp_top") or []:
        if isinstance(lp, dict):
            _merge(lp.get("typeId") or lp.get("type_id"), lp)
    return out


def _normalize_brief_direction(raw_dir: Any, category: str = "") -> str:
    d = str(raw_dir or "").strip().lower()
    if d in _VALID_BRIEF_DIRECTIONS:
        return d
    if "套利" in category or "arb" in d:
        return "arb"
    if _is_bearish_brief_category(category):
        return "short"
    if any(k in category for k in ("建仓", "囤货", "机会", "调仓", "做多", "买入")):
        return "long"
    return "neutral"


def _ground_brief_cards(
    cards: list[dict[str, Any]],
    snapshot: dict[str, Any] | None = None,
    prev_cards: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """对研判卡片执行严格后置校验、默认预警线填充与 diffBadge 计算。"""
    import math

    from services.infra.ui_text import text as t

    cand_by_id = _build_cand_lookup(snapshot)
    has_snap_cands = bool(cand_by_id)
    prev_by_tid: dict[int, str] = {}
    if isinstance(prev_cards, list):
        for pc in prev_cards:
            if not isinstance(pc, dict):
                continue
            try:
                ptid = int(pc.get("typeId") or 0)
            except (TypeError, ValueError):
                ptid = 0
            if ptid > 0 and ptid not in prev_by_tid:
                prev_by_tid[ptid] = _normalize_brief_direction(pc.get("direction"), str(pc.get("category") or ""))

    grounded: list[dict[str, Any]] = []
    for raw in cards:
        if not isinstance(raw, dict):
            continue
        card = dict(raw)
        category = str(card.get("category") or t("研判", "Analysis"))
        direction = _normalize_brief_direction(card.get("direction"), category)
        try:
            tid = int(card.get("typeId") or 0)
        except (TypeError, ValueError):
            tid = 0

        item_name = str(card.get("itemName") or "")
        has_bp = False
        cur_price = 0.0
        wl_buy_th = 0.0
        wl_sell_th = 0.0

        if tid > 0:
            if has_snap_cands and tid not in cand_by_id:
                tid = 0
            elif tid in cand_by_id:
                meta = cand_by_id[tid]
                if meta["name"]:
                    item_name = meta["name"]
                has_bp = bool(meta["has_blueprint"])
                cur_price = _safe_pos_float(meta["sell_price"]) or _safe_pos_float(meta["buy_price"])
                wl_buy_th = _safe_pos_float(meta["buy_threshold"])
                wl_sell_th = _safe_pos_float(meta["sell_threshold"])

        buy_line = _safe_pos_float(card.get("buyLine"))
        sell_line = _safe_pos_float(card.get("sellLine"))
        stop_loss = _safe_pos_float(card.get("stopLoss"))

        if buy_line > 0 and sell_line > 0 and buy_line >= sell_line:
            buy_line, sell_line = sell_line, buy_line

        if tid > 0 and cur_price > 0 and (buy_line <= 0 or sell_line <= 0):
            if buy_line <= 0:
                if wl_buy_th > 0:
                    buy_line = round(wl_buy_th, 2)
                elif direction == "short":
                    buy_line = round(cur_price * 0.90, 2)
                else:
                    buy_line = round(cur_price * 0.94, 2)
            if sell_line <= 0:
                if wl_sell_th > 0:
                    sell_line = round(wl_sell_th, 2)
                elif direction == "short":
                    sell_line = round(cur_price * 1.02, 2)
                else:
                    sell_line = round(cur_price * 1.09, 2)
            if buy_line >= sell_line:
                buy_line, sell_line = sell_line, buy_line

        try:
            roi = float(card.get("expectedRoiPct") or 0.0)
            if not math.isfinite(roi):
                roi = 0.0
        except (TypeError, ValueError):
            roi = 0.0

        horizon = str(card.get("horizon") or "7d").strip().lower()
        if horizon not in _VALID_BRIEF_HORIZONS:
            horizon = "7d"

        try:
            raw_conf = card.get("confidence")
            conf = int(float(raw_conf if raw_conf not in (None, "") else 50))
        except (TypeError, ValueError):
            conf = 50
        conf = max(0, min(100, conf))

        risk = str(card.get("riskLevel") or "med").strip().lower()
        if risk not in _VALID_BRIEF_RISK_LEVELS:
            risk = "med"

        diff_badge = ""
        if prev_cards is not None and tid > 0:
            prev_dir = prev_by_tid.get(tid)
            if prev_dir is None:
                diff_badge = t("新增", "New")
            elif prev_dir == direction:
                diff_badge = t("维持", "Maintained")
            else:
                diff_badge = t("方向反转", "Direction reversed")

        grounded.append(
            {
                "category": category,
                "categoryToken": str(card.get("categoryToken") or "ACCENT_CYAN"),
                "direction": direction,
                "typeId": tid,
                "itemName": item_name,
                "title": str(card.get("title") or ""),
                "reason": str(card.get("reason") or ""),
                "evidence": str(card.get("evidence") or ""),
                "actionHint": str(card.get("actionHint") or ""),
                "buyLine": round(buy_line, 2) if buy_line > 0 else 0.0,
                "sellLine": round(sell_line, 2) if sell_line > 0 else 0.0,
                "stopLoss": round(stop_loss, 2) if stop_loss > 0 else 0.0,
                "expectedRoiPct": round(roi, 2),
                "horizon": horizon,
                "confidence": conf,
                "riskLevel": risk,
                "hasBlueprint": has_bp,
                "currentPrice": round(cur_price, 2) if cur_price > 0 else 0.0,
                "currentPriceText": _fmt_brief_price(cur_price if cur_price > 0 else None),
                "diffBadge": diff_badge,
            }
        )
    return grounded


def _fmt_brief_price(val: float | None) -> str:
    if val is None or val <= 0:
        return "—"
    abs_v = abs(val)
    if abs_v >= 1e9:
        return f"{val / 1e9:.2f}B"
    if abs_v >= 1e6:
        return f"{val / 1e6:.2f}M"
    if abs_v >= 1e3:
        return f"{val / 1e3:.1f}K"
    return f"{val:,.2f}"


def _is_bearish_brief_category(category: str) -> bool:
    cat = str(category or "")
    return any(k in cat for k in ("止盈", "清仓", "风险", "减仓", "做空", "卖出"))
