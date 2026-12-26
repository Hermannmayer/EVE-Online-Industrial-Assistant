"""物品查询域 API：搜索建议、仪表盘（资产走势/挂单/产线占用/记账差异）、四宫格详情、市场树、全物品、可制造与多物品对比。"""

from __future__ import annotations

import asyncio
import csv
import io
import math
import threading
import time
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from core.cache import TtlLRUCache
from core.constants import TRADE_HUB_IDS, TRADE_HUBS
from core.container import get_container
from core.formatting import fmt_tag
from core.logger import log
from services.esi import char_config_resolver
from services.esi.char_capacity import (
    CAPACITY_LINE_MANUFACTURING,
    CAPACITY_LINE_REACTION,
    CAPACITY_LINE_RESEARCH,
    LINE_TYPES,
    capacity_line_for_category,
    char_line_usage,
    line_label,
)
from services.industry import launcher_service, plan_service
from services.industry.bom_expander import get_flat_materials
from services.industry.research_calculator import research_costs_batch
from services.infra import query_dashboard_service, user_settings
from services.infra.database_manager import get_db
from services.infra.name_resolver import resolve_stations_by_ids
from services.infra.terminology import term
from services.infra.ui_data_service import _JUNK_CATEGORY_IDS, _NOT_JUNK, query_suggest_items
from services.market import item_valuation_service, market_advice_service, market_browser_service, order_export
from services.market.price_history import get_history_summary
from services.storage import asset_snapshot_service, history_parquet_store, inventory_manager, wallet_import
from services.storage.inventory_manager import (
    STATE_BPC_INVENTABLE,
    STATE_BPO,
    STATE_IN_PLAN,
    STATE_NO_BLUEPRINT,
    get_production_state_flags,
    get_stock_and_order_flags,
)

router = APIRouter()

_ESI_BASE_URL = "https://esi.evetech.net/latest"
_ORDER_BOOK_ROWS = 10
_ORDER_CACHE_TTL_S = 300.0
_MARKET_PRICE_MAX_AGE_DAYS = 3
_MARKET_TIME_DISPLAY = "%m-%d %H:%M"
_RANGE_ALL_DAYS = 3650
_MIN_LINE_POINTS = 2
_JITA_RID = int(TRADE_HUB_IDS["Jita"])

_ASSET_SERIES: tuple[tuple[str, str, str], ...] = (
    ("total", "总资产", "PRIMARY"),
    ("orders", "挂单金额", "ACCENT_GREEN"),
    ("inventory", "库存材料", "ACCENT_ORANGE"),
    ("line_value", "运行中产线价值", "ACCENT_CYAN"),
    ("wallet", "钱包余额", "ACCENT_YELLOW"),
)

_LINE_COLORS: dict[str, str] = {
    CAPACITY_LINE_MANUFACTURING: "ACCENT_GREEN",
    CAPACITY_LINE_RESEARCH: "ACCENT_CYAN",
    CAPACITY_LINE_REACTION: "ACCENT_PURPLE",
}

_HUB_EMPIRE: dict[str, str] = {
    "Jita": "Caldari",
    "Amarr": "Amarr",
    "Dodixie": "Gallente",
    "Rens": "Minmatar",
    "Hek": "Minmatar",
}
_EMPIRE_ZH: dict[str, str] = {
    "Amarr": "艾玛",
    "Caldari": "加达里",
    "Gallente": "盖伦特",
    "Minmatar": "米玛塔尔",
}
_EMPIRE_TOKEN: dict[str, str] = {
    "Amarr": "ACCENT_YELLOW",
    "Caldari": "ACCENT_CYAN",
    "Gallente": "ACCENT_GREEN",
    "Minmatar": "ACCENT_RED",
}

_ADVICE_TITLES: dict[str, str] = {
    "two_sided": "两侧挂单划算",
    "take_orders": "直接吃单更划算",
    "avoid_thin": "薄市场：别挂大单",
    "no_data": "本地没有这只物品的挂单/成交数据",
}
_ADVICE_TOKENS: dict[str, str] = {
    "two_sided": "ACCENT_GREEN",
    "take_orders": "PRIMARY",
    "avoid_thin": "ACCENT_YELLOW",
    "no_data": "TEXT_SECONDARY",
}

_MFG_STATUS_TEXT: dict[str, str] = {
    "no_blueprint": "无蓝图",
    "no_price": "无价格",
    "no_materials": "无材料",
    "no_depth": "市场无买单",
}

_ALL_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("all", term.market_category("all")),
    ("unmanufacturable", term.market_category("unmanufacturable")),
    ("t1_mfg", term.market_category("t1_mfg")),
    ("t2_invention", term.market_category("t2_invention")),
    ("faction", term.market_category("faction")),
    ("reaction", term.market_category("reaction")),
    ("planetary", term.market_category("planetary")),
)

_MFG_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("all", term.market_category("all_manufacturable")),
    ("t1", term.market_category("t1_mfg")),
    ("t2", term.market_category("t2_invention")),
    ("faction", term.market_category("faction")),
    ("reaction", term.market_category("reaction")),
)

_STOCK_FILTER_STATE: dict[str, str] = {
    "no_blueprint": STATE_NO_BLUEPRINT,
    "has_bpo": STATE_BPO,
    "has_bpc_inventable": STATE_BPC_INVENTABLE,
    "in_plan": STATE_IN_PLAN,
}

_STOCK_FILTER_INDEX_KEYS: tuple[str, ...] = (
    "all",
    "in_stock",
    "has_orders",
    "both",
    "no_blueprint",
    "has_bpo",
    "has_bpc_inventable",
    "in_plan",
)

_COMPARE_COLS_MFG: list[tuple[str, int, str]] = [
    ("物品", 160, "name"),
    ("成本", 100, "cost"),
    ("收入", 100, "revenue"),
    ("利润", 100, "profit"),
    ("利润率%", 70, "margin"),
    ("评分", 60, "score"),
    ("时均ISK/h", 100, "isk_per_hour"),
    ("产能/天", 70, "runs_per_day"),
    ("状态", 90, "status"),
]
_COMPARE_COLS_TRADE: list[tuple[str, int, str]] = [
    ("物品", 160, "name"),
    ("买入", 100, "buy_cost"),
    ("卖出", 100, "sell_revenue"),
    ("毛利", 100, "gross_profit"),
    ("利润率%", 70, "margin"),
    ("评分", 60, "score"),
    ("每方利率", 90, "profit_per_m3"),
    ("状态", 90, "status"),
]

_order_cache_lock = threading.Lock()
_order_book_cache = TtlLRUCache(max_size=256, ttl_seconds=int(_ORDER_CACHE_TTL_S))
_station_name_cache = TtlLRUCache(max_size=4096, ttl_seconds=3600)
_score_cache = TtlLRUCache(max_size=2000, ttl_seconds=1800)


# ════════════════════════════════════════════════════════════
#  请求模型
# ════════════════════════════════════════════════════════════


class MarketLogsDiffRequest(BaseModel):
    """Marketlogs 导出差异预览与可选落库请求。"""

    csv_text: str | None = Field(default=None, description="直接粘贴或上传的挂单导出 CSV/TSV 文本")
    use_latest_export: bool = Field(default=False, description="是否从游戏默认 Marketlogs 目录自动读取最新文件")
    apply: bool = Field(default=False, description="true 时写入挂单并按 outcomes 落账")
    outcomes: list[dict[str, Any]] | None = Field(default=None, description="每条变动的处置结果，缺省按 filled 成交")


class WalletPasteRequest(BaseModel):
    """钱包交易流水粘贴或手填余额请求。"""

    raw_text: str = Field(default="", description="游戏「钱包 → 交易记录」Tab 分隔文本")
    amount_text: str | None = Field(default=None, description="直接手填的钱包金额（优先于 raw_text）")
    apply: bool = Field(default=True, description="是否写入 settings.json 并记当日资产快照")


class EsiOrdersSyncRequest(BaseModel):
    """ESI 挂单与钱包同步请求。"""

    include_corp: bool = True


class ScoreParams(BaseModel):
    """可制造清单评分参数。"""

    hub: str = "Jita"
    char_name: str = ""
    tax: float = Field(default=0.0, ge=0.0, le=100.0)
    bp_me: int = Field(default=0, ge=0, le=10)
    bp_te: int = Field(default=0, ge=0, le=20)
    price_type_mat: str = "sell"
    price_type_prod: str = "sell"
    system_id: int | None = None


class ManufacturableRequest(BaseModel):
    """可制造清单 12 列筛选与评分请求体。"""

    q: str = ""
    group_id: int | None = None
    category: str = "all"
    stock_filter: str = "all"
    sales_filter: str | float | int | None = "all"
    min_margin: float | None = None
    limit: int = Field(default=200, ge=1, le=1000)
    score_params: ScoreParams = Field(default_factory=ScoreParams)


class CompareItemInput(BaseModel):
    """对比物品条目。"""

    type_id: int
    name: str | None = None


class CompareRequest(BaseModel):
    """多物品 3 模式对比请求。"""

    items: list[CompareItemInput | int]
    mode: str = Field(default="manufacturing", description="manufacturing / mfg / trade / reaction")
    hub: str = "Jita"
    buy_hub: str | None = None
    sell_hub: str | None = None
    buy_side: str = "sell"
    sell_side: str = "sell"
    char_name: str = ""
    me: int = Field(default=0, ge=0, le=10)
    te: int = Field(default=0, ge=0, le=20)
    tax: float = Field(default=0.0, ge=0.0, le=100.0)


# ════════════════════════════════════════════════════════════
#  内部纯辅助函数
# ════════════════════════════════════════════════════════════


def _table_exists(db_key: str, table: str) -> bool:
    """检查指定库中是否存在目标表。"""
    row = get_db().query_one(
        db_key,  # type: ignore[arg-type]
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    )
    return row is not None


_ICON_CACHE_LOCK = threading.Lock()
_ICON_PRESENT_IDS: set[int] = set()
_ICON_CACHE_LOADED_AT = 0.0
_ICON_CACHE_TTL_S = 60.0


def _get_present_icon_ids() -> set[int]:
    """扫描本地图标缓存目录并返回已有 PNG 的 `type_id` 集合（带 60s 内存缓存）。"""
    global _ICON_CACHE_LOADED_AT, _ICON_PRESENT_IDS
    now = time.monotonic()
    if _ICON_CACHE_LOADED_AT > 0 and (now - _ICON_CACHE_LOADED_AT) < _ICON_CACHE_TTL_S:
        return _ICON_PRESENT_IDS
    with _ICON_CACHE_LOCK:
        now = time.monotonic()
        if _ICON_CACHE_LOADED_AT > 0 and (now - _ICON_CACHE_LOADED_AT) < _ICON_CACHE_TTL_S:
            return _ICON_PRESENT_IDS
        from core.paths import icon_cache_dir

        ids: set[int] = set()
        try:
            icon_dir = Path(icon_cache_dir())
            if icon_dir.is_dir():
                for entry in icon_dir.iterdir():
                    if entry.suffix.lower() == ".png" and entry.stem.isdigit():
                        ids.add(int(entry.stem))
        except OSError:
            log.debug("扫描本地图标目录失败", exc_info=True)
        _ICON_PRESENT_IDS = ids
        _ICON_CACHE_LOADED_AT = now
        return _ICON_PRESENT_IDS


def _icon_url(type_id: int) -> str:
    """仅当本地图标文件存在时返回静态图标接口路径，否则返回空串。"""
    tid = int(type_id)
    if tid <= 0:
        return ""
    return f"/api/icons/{tid}.png" if tid in _get_present_icon_ids() else ""


def _parse_iso_date(value: Any) -> date | None:
    text = str(value or "").strip()[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _range_window(range_key: str, today: date | None = None) -> tuple[int, date | None]:
    """区间键 → (取数天数上限, 自然起点日期)；``all`` 返回 ``(3650, None)``。"""
    ref = today or date.today()
    key = (range_key or "month").strip().lower()
    if key == "7d":
        return 7, ref - timedelta(days=6)
    if key == "month":
        start = ref.replace(day=1)
        return (ref - start).days + 1, start
    if key == "year":
        start = ref.replace(month=1, day=1)
        return (ref - start).days + 1, start
    return _RANGE_ALL_DAYS, None


def _normalize_asset_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """统一资产快照行键名，兼容 ``snap_date`` / ``date`` 与五条曲线字段。"""
    dt = str(row.get("date") or row.get("snap_date") or "")
    total = float(row.get("total") or 0.0)
    orders = float(row.get("orders") or 0.0)
    inventory = float(row.get("inventory") or 0.0)
    line_value = float(row.get("line_value") or 0.0)
    wallet = float(row.get("wallet") or 0.0)
    return {
        "date": dt,
        "snap_date": dt,
        "total": total,
        "orders": orders,
        "inventory": inventory,
        "line_value": line_value,
        "wallet": wallet,
    }


def _slice_asset_series(
    all_rows: Sequence[Mapping[str, Any]], range_key: str
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """按自然月/自然年裁剪快照，并在单点窗口补入前序锚点，返回 ``(序列, 基准行)``。"""
    normalized = [_normalize_asset_row(r) for r in all_rows]
    days, start = _range_window(range_key)
    if start is not None:
        trimmed = [
            r
            for r in normalized
            if (_parse_iso_date(r["date"]) is None or (_parse_iso_date(r["date"]) or start) >= start)
        ]
    else:
        trimmed = list(normalized)
    if len(trimmed) > days:
        trimmed = trimmed[-days:]

    earlier: list[tuple[date, dict[str, Any]]] = []
    if start is not None:
        for r in normalized:
            parsed = _parse_iso_date(r["date"])
            if parsed is not None and parsed < start:
                earlier.append((parsed, r))

    if len(trimmed) == _MIN_LINE_POINTS - 1 and earlier:
        anchor = max(earlier, key=lambda pair: pair[0])[1]
        trimmed = [dict(anchor), *trimmed]

    baseline: dict[str, Any] | None = None
    if trimmed:
        if earlier:
            baseline = dict(max(earlier, key=lambda pair: pair[0])[1])
        else:
            baseline = dict(trimmed[0])
    return trimmed, baseline


def _build_asset_summary(
    series_rows: Sequence[Mapping[str, Any]], baseline: Mapping[str, Any] | None
) -> list[dict[str, Any]]:
    """构造 5 行资产汇总表（最新值、基准值、变化额与环比/涨跌幅）。"""
    latest_row = series_rows[-1] if series_rows else None
    latest_date = str(latest_row.get("date") or "") if latest_row else ""
    effective_base = baseline
    if effective_base is not None and str(effective_base.get("date") or "") == latest_date:
        effective_base = None

    summary: list[dict[str, Any]] = []
    for key, label, token in _ASSET_SERIES:
        latest = float(latest_row.get(key) or 0.0) if latest_row is not None else None
        base = float(effective_base.get(key) or 0.0) if effective_base is not None else None
        if latest is None or base is None:
            delta: float | None = None
            delta_pct: float | None = None
            delta_text = "—"
            delta_pos = True
        else:
            delta = round(latest - base, 2)
            delta_pct = round(delta / base * 100.0, 2) if base else None
            delta_text = f"{delta:+,.2f} ({delta_pct:+.1f}%)" if delta_pct is not None else f"{delta:+,.2f}"
            delta_pos = delta >= 0
        summary.append(
            {
                "key": key,
                "label": label,
                "color_token": token,
                "latest": latest,
                "value_text": "" if latest is None else f"{latest:,.2f}",
                "base": base,
                "delta": delta,
                "delta_pct": delta_pct,
                "delta_text": delta_text,
                "delta_pos": delta_pos,
            }
        )
    return summary


def _char_status_meta(per_line: Mapping[str, tuple[int, int]]) -> tuple[str, str]:
    """返回角色总体产线状态 ``(文案, token)``。"""
    active_total = sum(per_line.get(line, (0, 0))[0] for line in LINE_TYPES)
    max_total = sum(per_line.get(line, (0, 0))[1] for line in LINE_TYPES)
    if active_total > max_total:
        return f"超员 +{active_total - max_total}", "ACCENT_RED"
    if active_total == 0:
        return "空闲", "ACCENT_GREEN"
    return "生产中", "PRIMARY"


def _ready_counts_by_char_line(plans: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str], int]:
    """统计 ``(char_name, line_type)`` 下 ``status == 'ready'`` 的待下线计划数。"""
    counts: dict[tuple[str, str], int] = {}
    for plan in plans:
        if str(plan.get("status") or "").lower() != "ready":
            continue
        char = str(plan.get("char_name") or "").strip()
        line = capacity_line_for_category(str(plan.get("category") or ""))
        counts[(char, line)] = counts.get((char, line), 0) + 1
    return counts


def _build_line_slots(active: int, maximum: int, cap: int, ready_n: int) -> list[dict[str, Any]]:
    """生成槽位色块数组，状态取值为 ``ready`` / ``active`` / ``free`` / ``overflow``。"""
    slot_count = max(int(cap), int(maximum), int(active), 1)
    ready_slots = min(max(int(ready_n), 0), max(int(active), 0))
    running_slots = max(int(active) - ready_slots, 0)
    slots: list[dict[str, Any]] = []
    for idx in range(slot_count):
        if idx >= max(int(maximum), 0):
            state = "overflow" if idx < active else "unusable"
        elif idx < ready_slots:
            state = "ready"
        elif idx < ready_slots + running_slots:
            state = "active"
        else:
            state = "free"
        slots.append({"index": idx, "state": state})
    return slots


def _compute_occupancy_payload(plans: list[dict[str, Any]]) -> dict[str, Any]:
    """构造查询页产线占用快照（兼容旧 ``rows`` 并补齐 QML 同款 3 行槽位与 ``readyN``）。"""
    try:
        per_char, line_caps = char_line_usage(plans)
        chars = char_config_resolver.get_character_list()
        line_types = (CAPACITY_LINE_MANUFACTURING, CAPACITY_LINE_RESEARCH, CAPACITY_LINE_REACTION)
        usage, legacy_rows, summary, slot_total = launcher_service.compute_occupancy_snapshot(plans, chars, line_types)
    except Exception:
        log.debug("计算查询页产线占用失败", exc_info=True)
        return {"summary": "", "slot_total": 0, "rows": [], "by_char": [], "usage": {}}

    ready = _ready_counts_by_char_line(plans)
    by_char: list[dict[str, Any]] = []
    row_by_name: dict[str, dict[str, Any]] = {}
    for char, per_line in per_char:
        status_text, status_token = _char_status_meta(per_line)
        lines_data: list[dict[str, Any]] = []
        for line in LINE_TYPES:
            active, maximum = per_line.get(line, (0, 0))
            cap = int(line_caps.get(line, maximum))
            ready_n = int(ready.get((char or "", line), 0))
            free_n = max(int(maximum) - int(active), 0)
            lines_data.append(
                {
                    "key": line,
                    "line": line,
                    "label": line_label(line),
                    "color_token": _LINE_COLORS.get(line, "PRIMARY"),
                    "active": int(active),
                    "max": int(maximum),
                    "cap": cap,
                    "readyN": ready_n,
                    "readyText": f"待下线 {ready_n}" if ready_n else "",
                    "freeN": free_n,
                    "detailText": f"{line_label(line)} 已占 {int(active)} / 上限 {int(maximum)}"
                    + (f" · 待下线 {ready_n}" if ready_n else "")
                    + f" · 空闲 {free_n}",
                    "slots": _build_line_slots(int(active), int(maximum), cap, ready_n),
                }
            )
        char_display = char or "(未分配)"
        block: dict[str, Any] = {
            "name": char_display,
            "statusText": status_text,
            "statusToken": status_token,
            "slotTotal": slot_total,
            "lines": lines_data,
        }
        by_char.append(block)
        row_by_name[char_display] = block

    merged_rows: list[dict[str, Any]] = []
    for row in legacy_rows:
        enriched = row_by_name.get(str(row.get("name") or ""))
        merged_rows.append(enriched if enriched is not None else row)

    return {
        "summary": summary,
        "slot_total": slot_total,
        "rows": merged_rows if merged_rows else by_char,
        "by_char": by_char,
        "usage": usage,
    }


def _load_char_name_map() -> dict[int, str]:
    """从 ``user.db`` 的 ``esi_tokens`` 与 ``characters`` 读取 ``character_id -> 名称``。"""
    db = get_db()
    out: dict[int, str] = {}
    if _table_exists("user", "characters"):
        try:
            for c in db.query_all("user", "SELECT char_id, name FROM characters"):
                if c["char_id"] is not None:
                    out[int(c["char_id"])] = str(c["name"] or "")
        except Exception:
            log.debug("读取 characters 角色名失败", exc_info=True)
    if _table_exists("user", "esi_tokens"):
        try:
            for row in db.query_all("user", "SELECT character_id, character_name FROM esi_tokens"):
                if row["character_id"] is not None and row["character_name"]:
                    out[int(row["character_id"])] = str(row["character_name"])
        except Exception:
            log.debug("读取 esi_tokens 角色名失败", exc_info=True)
    return out


def _format_market_time(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text[:16]
    if moment.hour or moment.minute:
        return moment.strftime(_MARKET_TIME_DISPLAY)
    return moment.strftime("%m-%d")


def _is_fresh_market_time(raw: str, *, now: datetime | None = None) -> bool:
    try:
        moment = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    if moment.tzinfo is not None:
        moment = moment.replace(tzinfo=None)
    return (now or datetime.now()) - moment <= timedelta(days=_MARKET_PRICE_MAX_AGE_DAYS)


def _evaluate_order_position(price: float, is_buy: bool, raw_quote: Mapping[str, Any] | None) -> dict[str, Any]:
    """比较挂单价与全市场最优价，返回四态排名 ``first`` / ``tied_first`` / ``not_first`` / ``unknown``。"""
    if not raw_quote:
        return {
            "position_status": "unknown",
            "position_text": "无法判定",
            "position_detail": "无本地行情",
            "position_token": "TEXT_SECONDARY",
            "market_best_price": None,
            "market_time": "",
            "is_not_first": False,
        }
    try:
        best_price = float(raw_quote.get("buy" if is_buy else "sell") or 0.0)
    except (TypeError, ValueError):
        best_price = 0.0
    time_text = str(raw_quote.get("time") or "")
    if best_price <= 0:
        reason = str(raw_quote.get("reason") or "无本地行情")
        return {
            "position_status": "unknown",
            "position_text": "无法判定",
            "position_detail": reason,
            "position_token": "TEXT_SECONDARY",
            "market_best_price": None,
            "market_time": _format_market_time(time_text),
            "is_not_first": False,
        }
    if not _is_fresh_market_time(time_text):
        return {
            "position_status": "unknown",
            "position_text": "无法判定",
            "position_detail": "行情过期",
            "position_token": "TEXT_SECONDARY",
            "market_best_price": best_price,
            "market_time": _format_market_time(time_text),
            "is_not_first": False,
        }
    when = _format_market_time(time_text)
    detail = f"最优 {best_price:,.2f}" + (f"，行情 {when}" if when else "")
    if abs(price - best_price) < 1e-6:
        return {
            "position_status": "tied_first",
            "position_text": "并列最优",
            "position_detail": detail,
            "position_token": "TEXT_PRIMARY",
            "market_best_price": best_price,
            "market_time": when,
            "is_not_first": False,
        }
    better = price > best_price if is_buy else price < best_price
    if better:
        return {
            "position_status": "first",
            "position_text": "首位",
            "position_detail": detail,
            "position_token": "TEXT_PRIMARY",
            "market_best_price": best_price,
            "market_time": when,
            "is_not_first": False,
        }
    return {
        "position_status": "not_first",
        "position_text": "不在首位",
        "position_detail": detail,
        "position_token": "ACCENT_RED",
        "market_best_price": best_price,
        "market_time": when,
        "is_not_first": True,
    }


def _classify_order_changes(
    before: Mapping[int, Mapping[str, Any]],
    after: Mapping[int, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """对比导入前后同归属组挂单，产出 ``gone`` 与 ``partial`` 变动清单（不扣税费）。"""
    changes: list[dict[str, Any]] = []
    for order_id, old in before.items():
        new = after.get(order_id)
        old_remain = int(old.get("volume_remain") or 0)
        price = float(old.get("price") or 0.0)
        is_buy = bool(old.get("is_buy"))
        if new is None:
            if old_remain <= 0:
                continue
            changes.append(_make_change_row(order_id, old, "gone", old_remain, price, is_buy, None))
            continue
        new_remain = int(new.get("volume_remain") or 0)
        sold = old_remain - new_remain
        if sold > 0:
            changes.append(_make_change_row(order_id, old, "partial", sold, price, is_buy, new_remain))
    return changes


def _make_change_row(
    order_id: int,
    record: Mapping[str, Any],
    kind: str,
    volume: int,
    price: float,
    is_buy: bool,
    new_remain: int | None,
) -> dict[str, Any]:
    name = str(record.get("type_name") or "") or f"#{int(record.get('type_id') or 0)}"
    return {
        "order_id": int(order_id),
        "type_id": int(record.get("type_id") or 0),
        "name": name,
        "is_buy": 1 if is_buy else 0,
        "price": price,
        "volume": int(volume),
        "delta": round(int(volume) * price * (-1.0 if is_buy else 1.0), 2),
        "kind": kind,
        "kind_text": "本次导出里没有了" if kind == "gone" else "数量变少",
        "new_remain": new_remain,
        "default_outcome": "filled",
    }


def _parse_amount_text(text: Any) -> float | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    cleaned = raw.replace(",", "").replace("_", "").replace(" ", "").replace("isk", "").replace("ISK", "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def _fill_station_names_inplace(records: list[dict[str, Any]]) -> None:
    missing = {int(r["location_id"]) for r in records if not r.get("location_name") and r.get("location_id")}
    if not missing:
        return
    try:
        resolved = resolve_stations_by_ids(missing)
    except Exception:
        log.warning("空间站名补全失败 count=%s", len(missing), exc_info=True)
        return
    for record in records:
        if record.get("location_name") or not record.get("location_id"):
            continue
        found = resolved.get(int(record["location_id"]))
        if found and found[0]:
            record["location_name"] = str(found[0])


def _best_index(values: Sequence[float], *, highest: bool) -> int:
    eligible = [v for v in values if v > 0]
    if not eligible:
        return -1
    target = max(eligible) if highest else min(eligible)
    for i, v in enumerate(values):
        if v > 0 and v == target:
            return i
    return -1


def _build_hub_prices(type_id: int) -> tuple[list[dict[str, Any]], str]:
    """查询 5 大贸易中心 ``MAX(fetch_time)`` 最新报价，计算归一化柱长与最优买卖标识。"""
    db = get_db()
    rows_by_rid: dict[int, dict[str, Any]] = {}
    if _table_exists("mkt", "market_prices"):
        rids = [int(TRADE_HUB_IDS[h]) for h in TRADE_HUBS if h in TRADE_HUB_IDS]
        if rids:
            ph = ",".join("?" * len(rids))
            raw_rows = db.query_all(
                "mkt",
                f"SELECT mp.region_id, mp.sell_price, mp.buy_price, mp.adjusted_price, "
                f"mp.buy_volume, mp.sell_volume, mp.fetch_time "
                f"FROM market_prices mp "
                f"JOIN ("
                f"  SELECT region_id, MAX(fetch_time) AS max_ft FROM market_prices "
                f"  WHERE type_id = ? AND region_id IN ({ph}) GROUP BY region_id"
                f") latest ON latest.region_id = mp.region_id AND COALESCE(mp.fetch_time, '') = COALESCE(latest.max_ft, '') "
                f"WHERE mp.type_id = ?",
                (type_id, *rids, type_id),
            )
            for raw in raw_rows:
                r = dict(raw)
                rows_by_rid[int(r.get("region_id") or 0)] = r

    buys: list[float] = []
    sells: list[float] = []
    hub_prices: list[dict[str, Any]] = []
    for hub in TRADE_HUBS:
        rid = int(TRADE_HUB_IDS[hub])
        hub_raw = rows_by_rid.get(rid, {})
        sp = float(hub_raw.get("sell_price") or 0.0)
        bp = float(hub_raw.get("buy_price") or 0.0)
        avg_p = (sp + bp) / 2.0 if (sp > 0 and bp > 0) else (sp or bp or float(hub_raw.get("adjusted_price") or 0.0))
        buys.append(bp)
        sells.append(sp)
        emp = _HUB_EMPIRE.get(hub, "")
        hub_prices.append(
            {
                "region_id": rid,
                "region_name": hub,
                "hub": hub,
                "empire": _EMPIRE_ZH.get(emp, emp),
                "empire_token": _EMPIRE_TOKEN.get(emp, ""),
                "sell_price": sp,
                "buy_price": bp,
                "avg_price": avg_p,
                "buy_volume": int(hub_raw.get("buy_volume") or 0),
                "sell_volume": int(hub_raw.get("sell_volume") or 0),
                "fetch_time": str(hub_raw.get("fetch_time") or ""),
            }
        )

    max_buy = max(buys) if buys else 0.0
    max_sell = max(sells) if sells else 0.0
    best_buy_idx = _best_index(buys, highest=True)
    best_sell_idx = _best_index(sells, highest=False)
    for i, item in enumerate(hub_prices):
        item["buy_pos"] = (item["buy_price"] / max_buy) if max_buy > 0 else 0.0
        item["sell_pos"] = (item["sell_price"] / max_sell) if max_sell > 0 else 0.0
        item["best_buy"] = i == best_buy_idx
        item["best_sell"] = i == best_sell_idx

    parts: list[str] = []
    if best_buy_idx >= 0:
        b = hub_prices[best_buy_idx]
        parts.append(f"买价最高：{b['hub']} {b['buy_price']:,.2f}")
    if best_sell_idx >= 0:
        s = hub_prices[best_sell_idx]
        parts.append(f"卖价最低：{s['hub']} {s['sell_price']:,.2f}")
    summary = " · ".join(parts) if parts else "该物品在 5 个贸易中心均无价格数据"
    return hub_prices, summary


async def _fetch_esi_order_side(
    client: Any, url: str, type_id: int, order_type: str
) -> tuple[int | None, list[dict[str, Any]]]:
    base = f"{url}?type_id={type_id}&order_type={order_type}"
    status, first, headers = await client.fetch_state(f"{base}&page=1")
    if status is None:
        return None, []
    if status == 404:
        return 404, []
    try:
        pages = min(int(headers.get("X-Pages", 1)), 20)
    except (TypeError, ValueError):
        pages = 1
    rows: list[dict[str, Any]] = list(first or [])
    for page in range(2, pages + 1):
        st, chunk, _ = await client.fetch_state(f"{base}&page={page}")
        if st is None:
            return None, []
        rows.extend(chunk or [])
    return status, rows


async def _resolve_order_station_names(client: Any, location_ids: list[int]) -> None:
    need = [int(lid) for lid in location_ids if lid and _station_name_cache.get(str(int(lid))) is None]
    if not need:
        return
    try:
        local = resolve_stations_by_ids(set(need))
        for lid in need:
            name = (local.get(lid) or ("", ""))[0]
            if name:
                _station_name_cache.set(str(lid), str(name))
    except Exception:
        log.warning("本地空间站名解析失败 count=%s", len(need), exc_info=True)

    missing = [lid for lid in need if _station_name_cache.get(str(lid)) is None and lid < 1_000_000_000_000]
    if not missing:
        return
    url = f"{_ESI_BASE_URL}/universe/names/"
    for start in range(0, len(missing), 1000):
        chunk = missing[start : start + 1000]
        try:
            data = await client.post(url, json=chunk)
            if isinstance(data, list):
                for entry in data:
                    name = str(entry.get("name") or "")
                    if name and entry.get("id"):
                        _station_name_cache.set(str(int(entry["id"])), name)
        except Exception:
            log.debug("ESI /universe/names/ 批量解析空间站名失败", exc_info=True)


async def _fetch_live_orders_async(type_id: int, region_id: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from services.esi.client import APIClient

    url = f"{_ESI_BASE_URL}/markets/{region_id}/orders/"
    async with APIClient(timeout=20) as client:
        (buy_status, buy_raw), (sell_status, sell_raw) = await asyncio.gather(
            _fetch_esi_order_side(client, url, type_id, "buy"),
            _fetch_esi_order_side(client, url, type_id, "sell"),
        )
        if buy_status is None or sell_status is None:
            raise RuntimeError("ESI 订单拉取失败（网络/限流）")
        buy_top = sorted(buy_raw, key=lambda o: float(o.get("price") or 0.0), reverse=True)[:_ORDER_BOOK_ROWS]
        sell_top = sorted(sell_raw, key=lambda o: float(o.get("price") or 0.0))[:_ORDER_BOOK_ROWS]
        loc_ids = list({int(o.get("location_id") or 0) for o in buy_top + sell_top if o.get("location_id")})
        await _resolve_order_station_names(client, loc_ids)

    def _fmt(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx, o in enumerate(rows, start=1):
            lid = int(o.get("location_id") or 0)
            out.append(
                {
                    "rank": idx,
                    "order_id": int(o.get("order_id") or 0),
                    "price": float(o.get("price") or 0.0),
                    "volume_remain": int(o.get("volume_remain") or 0),
                    "volume_total": int(o.get("volume_total") or 0),
                    "location_id": lid,
                    "location_name": _station_name_cache.get(str(lid)) or str(lid),
                    "issued": str(o.get("issued") or ""),
                    "duration": int(o.get("duration") or 0),
                }
            )
        return out

    return _fmt(buy_top), _fmt(sell_top)


def _flatten_market_tree(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把 ``[{id, p, n}]`` 转为深度优先扁平节点列表。"""
    by_id = {d["id"]: d for d in items}
    children: dict[Any, list[dict[str, Any]]] = {}
    roots: list[dict[str, Any]] = []
    for d in items:
        parent = d.get("p")
        if parent is not None and parent in by_id:
            children.setdefault(parent, []).append(d)
        else:
            roots.append(d)

    out: list[dict[str, Any]] = []

    def _walk(node: dict[str, Any], depth: int, parent: Any) -> None:
        kids = children.get(node["id"], [])
        out.append(
            {
                "id": int(node["id"]),
                "parent": int(parent) if parent is not None else None,
                "name": str(node["n"]),
                "depth": depth,
                "has_children": bool(kids),
            }
        )
        for kid in kids:
            _walk(kid, depth + 1, node["id"])

    for root in roots:
        _walk(root, 0, None)
    return out


def _subtree_group_ids(flat_nodes: Sequence[Mapping[str, Any]], root_id: int) -> list[int]:
    start = next((i for i, r in enumerate(flat_nodes) if int(r["id"]) == int(root_id)), None)
    if start is None:
        return [int(root_id)]
    depth = int(flat_nodes[start]["depth"])
    out = [int(root_id)]
    for node in flat_nodes[start + 1 :]:
        if int(node["depth"]) <= depth:
            break
        out.append(int(node["id"]))
    return out


def _subtree_category_counts(
    flat_nodes: Sequence[Mapping[str, Any]],
    product_groups: Mapping[int, int],
    category_sets: Mapping[str, set[int]],
) -> dict[int, dict[str, int]]:
    counts: dict[int, dict[str, int]] = {int(node["id"]): {} for node in flat_nodes}
    for tid, gid in product_groups.items():
        bucket = counts.get(int(gid))
        if bucket is None:
            continue
        for cat_key, id_set in category_sets.items():
            if tid in id_set:
                bucket[cat_key] = bucket.get(cat_key, 0) + 1
    for node in reversed(flat_nodes):
        parent = node.get("parent")
        if parent is not None and int(parent) in counts:
            parent_bucket = counts[int(parent)]
            for cat_key, n in counts[int(node["id"])].items():
                parent_bucket[cat_key] = parent_bucket.get(cat_key, 0) + n
    return counts


def _mfg_category_sets() -> dict[str, set[int]]:
    repo = get_container().blueprint_repo
    return {
        "all": set(repo.get_all_product_ids("manufacturing")),
        "t1": set(repo.get_t1_manufacturable_product_ids()),
        "t2": set(repo.get_t2_manufacturable_product_ids()),
        "faction": set(repo.get_faction_manufacturable_product_ids()),
        "reaction": set(repo.get_all_product_ids("reaction")),
    }


def _resolve_prod_cat_key(category: str, category_index: int | None) -> str:
    if category_index is not None and 0 <= category_index < len(_ALL_CATEGORIES):
        return _ALL_CATEGORIES[category_index][0]
    raw = (category or "").strip()
    if raw.isdigit():
        idx = int(raw)
        if 0 <= idx < len(_ALL_CATEGORIES):
            return _ALL_CATEGORIES[idx][0]
    lowered = raw.lower()
    for key, label in _ALL_CATEGORIES:
        if lowered == key or raw == label:
            return key
    aliases = {
        "t1": "t1_mfg",
        "t2": "t2_invention",
        "unmfg": "unmanufacturable",
    }
    return aliases.get(lowered, "")


def _resolve_mfg_cat_key(category: str | int | None) -> str:
    if category is None:
        return "all"
    raw = str(category).strip()
    if raw.isdigit():
        idx = int(raw)
        if 0 <= idx < len(_MFG_CATEGORIES):
            return _MFG_CATEGORIES[idx][0]
    lowered = raw.lower()
    for key, label in _MFG_CATEGORIES:
        if lowered == key or raw == label:
            return key
    aliases = {"t1_mfg": "t1", "t2_invention": "t2", "all_manufacturable": "all"}
    return aliases.get(lowered, "all")


def _parse_sales_threshold(sales_filter: str | float | int | None) -> float:
    if sales_filter is None:
        return 0.0
    if isinstance(sales_filter, (int, float)):
        return max(0.0, float(sales_filter))
    raw = str(sales_filter).strip().lower().replace("≥", "").replace(">=", "")
    if not raw or raw == "all" or raw == "全部":
        return 0.0
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.0


def _resolve_stock_filter_key(stock_filter: str | int | None) -> str:
    if stock_filter is None:
        return "all"
    raw = str(stock_filter).strip()
    if raw.isdigit():
        idx = int(raw)
        if 0 <= idx < len(_STOCK_FILTER_INDEX_KEYS):
            return _STOCK_FILTER_INDEX_KEYS[idx]
    lowered = raw.lower()
    zh_map = {
        "全部": "all",
        "库中有": "in_stock",
        "有挂单": "has_orders",
        "库中有且有挂单": "both",
        "无蓝图": "no_blueprint",
        "有原图待拷贝": "has_bpo",
        "有拷贝待发明": "has_bpc_inventable",
        "正在制造": "in_plan",
    }
    return zh_map.get(raw, lowered or "all")


def _run_manufacturable_query(req: ManufacturableRequest) -> dict[str, Any]:
    """执行可制造清单 5 维筛选与批量制造评分，输出 12 列完整数据。"""
    sp = req.score_params
    hub = sp.hub if sp.hub in TRADE_HUB_IDS else "Jita"
    region_id = int(TRADE_HUB_IDS[hub])

    cat_key = _resolve_mfg_cat_key(req.category)
    stock_key = _resolve_stock_filter_key(req.stock_filter)
    sales_threshold = _parse_sales_threshold(req.sales_filter)
    min_margin = req.min_margin

    if req.q.strip():
        raw_items = market_browser_service.search_items(req.q.strip(), region_id)
    elif req.group_id is not None:
        flat = _flatten_market_tree(get_container().blueprint_repo.get_manufacturable_market_tree())
        group_ids = _subtree_group_ids(flat, int(req.group_id))
        raw_items = market_browser_service.fetch_items(group_ids, region_id, manufacturable_only=True)
    else:
        raw_items = market_browser_service.fetch_items(None, region_id, manufacturable_only=True)

    cat_sets = _mfg_category_sets()
    allowed_ids = cat_sets.get(cat_key, cat_sets["all"])
    rows = [r for r in raw_items if int(r["id"]) in allowed_ids]

    if rows:
        tids = [int(r["id"]) for r in rows]
        stock_flags = get_stock_and_order_flags(tids, db=get_container().db)
        state_flags = get_production_state_flags(tids, db=get_container().db)
        filtered: list[dict[str, Any]] = []
        for r in rows:
            tid = int(r["id"])
            stocked, listed = stock_flags.get(tid, (False, False))
            states = state_flags.get(tid, frozenset())
            r["_stock"] = stocked
            r["_orders"] = listed
            r["_state"] = sorted(states)
            ok = True
            if stock_key == "in_stock":
                ok = stocked
            elif stock_key == "has_orders":
                ok = listed
            elif stock_key == "both":
                ok = stocked and listed
            elif stock_key in _STOCK_FILTER_STATE:
                ok = _STOCK_FILTER_STATE[stock_key] in states
            if ok:
                filtered.append(r)
        rows = filtered

    history_missing = False
    history_stale = False
    if rows:
        summary = get_history_summary([int(r["id"]) for r in rows], region_id=_JITA_RID, _db=get_container().db)
        for r in rows:
            hist = summary.get(int(r["id"]))
            r["oc"] = hist["oc"] if hist else None
            r["ocv"] = hist["vol"] if hist else None
        history_missing = all(r.get("ocv") is None for r in rows)
        history_stale = (
            bool(summary) and not history_missing and all(bool(item.get("stale")) for item in summary.values())
        )
        if sales_threshold > 0:
            rows = [r for r in rows if r.get("ocv") is not None and float(r["ocv"]) >= sales_threshold]

    total_matched = len(rows)
    target_rows = rows[: req.limit]

    char_cfg = char_config_resolver.get_character(sp.char_name) if sp.char_name else None
    system_id = sp.system_id if sp.system_id is not None else inventory_manager.get_default_mat_hangar_system_id()
    research_costs: dict[int, float | None] | None = None
    batch_market: dict[int, dict[str, float | int | None]] = {}
    if target_rows:
        target_ids = [int(r["id"]) for r in target_rows]
        try:
            batch_market = get_container().market_repo.get_batch_market_snapshot(target_ids, region_id)
        except Exception:
            log.warning("可制造清单批量市场快照读取失败 hub=%s", hub, exc_info=True)
        try:
            with get_container().db.connect("bp") as bp_conn:
                research_costs = research_costs_batch(bp_conn, target_ids, solar_system_id=system_id)
        except Exception:
            log.warning("可制造清单批量研究成本预计算失败，退回逐件计算", exc_info=True)
            research_costs = None

    scoring = get_container().scoring_service()
    has_any_prices = False
    try:
        has_any_prices = get_container().market_repo.has_any_prices()
    except Exception:
        log.debug("检查 market_prices 数据存在性失败", exc_info=True)

    output_items: list[dict[str, Any]] = []
    for r in target_rows:
        tid = int(r["id"])
        use_tiered = sp.price_type_mat == "tiered"
        svc_mat_type = "sell" if use_tiered else sp.price_type_mat
        cache_key = f"{tid}|mfg|{hub}|{sp.char_name}|{sp.tax}|{sp.bp_me}|{sp.bp_te}|{svc_mat_type}|{sp.price_type_prod}|{system_id or ''}"
        score_res = _score_cache.get(cache_key)
        if not score_res:
            try:
                score_res = scoring.calc_manufacturing_score(
                    tid,
                    char_cfg or {},
                    hub,
                    hub,
                    sp.tax,
                    price_type_mat=svc_mat_type,
                    price_type_prod=sp.price_type_prod,
                    bp_me=sp.bp_me,
                    bp_te=sp.bp_te,
                    system_id=system_id,
                    research_costs=research_costs,
                )
                _score_cache.set(cache_key, score_res)
            except Exception as exc:
                log.debug("计算制造评分失败 type_id=%s", tid, exc_info=True)
                score_res = {"status": f"错误: {exc}"}

        if use_tiered and isinstance(score_res, dict) and score_res.get("materials"):
            from services.infra import user_settings
            from services.market import tiered_pricing

            raw_mats = score_res.get("materials") or []
            mids = [int(m["type_id"]) for m in raw_mats if m.get("type_id")]
            c_inst = get_container()
            tmap = tiered_pricing.get_tiered_prices(
                c_inst.db,
                c_inst.pricing_service,
                mids,
                hub=hub,
                global_mode="tiered",
                overrides=user_settings.get_material_price_overrides(),
            )
            if tmap:
                eff_mat_cost = 0.0
                for m in raw_mats:
                    mid = int(m.get("type_id") or 0)
                    q = float(m.get("qty_per_run") or m.get("base_qty") or m.get("quantity") or 0.0)
                    u = float(tmap[mid]["unit_price"]) if mid in tmap else float(m.get("unit_price") or 0.0)
                    eff_mat_cost += q * u
                bd = dict(score_res.get("breakdown") or {})
                fees = float(score_res.get("fees_per_run") or bd.get("job_cost") or 0.0)
                rev = float(score_res.get("revenue_per_run") or 0.0)
                out_qty = max(float(score_res.get("output_qty") or 1.0), 1.0)
                total_cost = eff_mat_cost + fees
                profit_r = rev - total_cost
                score_res = dict(score_res)
                score_res["material_cost_per_run"] = eff_mat_cost
                score_res["cost_per_run"] = total_cost
                score_res["cost_per_unit"] = total_cost / out_qty
                score_res["profit_per_run"] = profit_r
                score_res["margin_pct"] = (profit_r / total_cost * 100.0) if total_cost > 0 else 0.0

        margin_pct = score_res.get("margin_pct")
        if min_margin is not None:
            if margin_pct is None or float(margin_pct) < min_margin:
                continue

        hours_per_run = float(score_res.get("hours_per_run") or 1.0) or 1.0
        runs_per_day = 24.0 / hours_per_run
        status_code = str(score_res.get("status") or "")
        cost_per_unit = score_res.get("cost_per_unit")
        revenue_per_unit = score_res.get("revenue_per_unit")
        profit_per_unit = (
            float(revenue_per_unit) - float(cost_per_unit)
            if isinstance(revenue_per_unit, (int, float)) and isinstance(cost_per_unit, (int, float))
            else None
        )
        mkt = batch_market.get(tid, {})
        bvol = float(mkt.get("bv") or 0.0)
        profit_per_run = float(score_res.get("profit_per_run") or 0.0)
        daily_profit = profit_per_run * min(runs_per_day, bvol)
        veto = status_code or (bvol == 0 and "no_depth")
        tag = fmt_tag(daily_profit, veto)

        output_items.append(
            {
                "type_id": tid,
                "icon_url": _icon_url(tid),
                "zh_name": r.get("z") or "",
                "en_name": r.get("e") or "",
                "buy_price": mkt.get("bp") if mkt.get("bp") is not None else r.get("bp"),
                "sell_price": mkt.get("sp") if mkt.get("sp") is not None else r.get("sp"),
                "cost_per_unit": cost_per_unit,
                "revenue_per_unit": revenue_per_unit,
                "profit_per_unit": profit_per_unit,
                "profit_per_run": profit_per_run,
                "runs_per_day": round(runs_per_day, 2),
                "daily_order_count": r.get("oc"),
                "daily_volume": r.get("ocv"),
                "status": status_code,
                "status_text": _MFG_STATUS_TEXT.get(status_code, status_code) if status_code else "",
                "margin_pct": margin_pct,
                "isk_per_hour": score_res.get("isk_per_hour"),
                "daily_profit": round(daily_profit, 2),
                "score": score_res.get("score"),
                "tag": tag,
                "in_stock": bool(r.get("_stock")),
                "has_orders": bool(r.get("_orders")),
                "state_flags": r.get("_state") or [],
                "breakdown": score_res.get("breakdown") or {},
                "mc": cost_per_unit,
                "mr": profit_per_unit,
                "mh": round(runs_per_day, 2),
                "oc": r.get("oc"),
                "ocv": r.get("ocv"),
                "ms": status_code,
                "mm": margin_pct,
            }
        )

    return {
        "hub": hub,
        "region_id": region_id,
        "category": cat_key,
        "stock_filter": stock_key,
        "sales_threshold": sales_threshold,
        "min_margin": min_margin,
        "items": output_items,
        "count": len(output_items),
        "total_matched": total_matched,
        "has_any_prices": has_any_prices,
        "history_missing": history_missing,
        "history_stale": history_stale,
        "categories": [{"key": k, "label": lbl} for k, lbl in _MFG_CATEGORIES],
        "stock_filters": [
            {"key": "all", "label": "全部"},
            {"key": "in_stock", "label": "库中有"},
            {"key": "has_orders", "label": "有挂单"},
            {"key": "both", "label": "库中有且有挂单"},
            {"key": "no_blueprint", "label": "无蓝图"},
            {"key": "has_bpo", "label": "有原图待拷贝"},
            {"key": "has_bpc_inventable", "label": "有拷贝待发明"},
            {"key": "in_plan", "label": "正在制造"},
        ],
        "sales_filters": [
            {"key": "all", "label": "全部", "threshold": 0},
            {"key": "1", "label": "≥1", "threshold": 1},
            {"key": "10", "label": "≥10", "threshold": 10},
            {"key": "100", "label": "≥100", "threshold": 100},
            {"key": "1000", "label": "≥1000", "threshold": 1000},
        ],
    }


def _load_plans_safe() -> list[dict[str, Any]]:
    try:
        return list(plan_service.load_plans_for_wizard() or [])
    except Exception:
        log.debug("load_plans_for_wizard 失败，退回直读 production_plans", exc_info=True)
        return [
            dict(r) for r in get_db().query_all("user", "SELECT * FROM production_plans ORDER BY id DESC LIMIT 300")
        ]


def _load_open_orders_enriched(
    corp_wallet: bool | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """读取挂单并补全名称、角色与市场排名状态；卖单升序、买单降序。"""
    db = get_db()
    records = query_dashboard_service.load_open_orders()
    if records is None:
        records = []
    if not records and not _table_exists("user", "open_orders") and _table_exists("user", "player_orders"):
        raw = db.query_all("user", "SELECT * FROM player_orders ORDER BY is_buy_order DESC, price DESC LIMIT 300")
        records = [
            query_dashboard_service.normalize_order(
                {
                    **dict(r),
                    "is_buy": r["is_buy_order"],
                }
            )
            for r in raw
        ]

    if corp_wallet is False:
        records = [r for r in records if not int(r.get("is_corp") or 0)]

    if records:
        query_dashboard_service.fill_type_names(records)
        _fill_station_names_inplace(records)

    char_map = _load_char_name_map()
    local_quotes = query_dashboard_service.load_market_quotes(records) if records else {}

    enriched: list[dict[str, Any]] = []
    for r in records:
        order_id = int(r.get("order_id") or 0)
        type_id = int(r.get("type_id") or 0)
        char_id = int(r.get("char_id") or 0)
        is_buy = bool(r.get("is_buy"))
        price = float(r.get("price") or 0.0)
        pos = _evaluate_order_position(price, is_buy, local_quotes.get(order_id))
        name = str(r.get("type_name") or "") or (f"#{type_id}" if type_id else "—")
        location_name = str(r.get("location_name") or "") or (
            f"#{int(r['location_id'])}" if r.get("location_id") else "—"
        )
        char_name = (char_map.get(char_id) or f"#{char_id}") if char_id else "—"
        enriched.append(
            {
                **r,
                "name": name,
                "location_name": location_name,
                "char_name": char_name,
                "icon_url": _icon_url(type_id),
                **pos,
            }
        )

    buy_orders = sorted(
        (o for o in enriched if o.get("is_buy")), key=lambda o: float(o.get("price") or 0.0), reverse=True
    )
    sell_orders = sorted((o for o in enriched if not o.get("is_buy")), key=lambda o: float(o.get("price") or 0.0))

    total_value = round(sum(float(o.get("price") or 0.0) * int(o.get("volume_remain") or 0) for o in enriched), 2)
    imported_times = [str(o.get("imported_at") or "") for o in enriched if o.get("imported_at")]
    last_import_at = max(imported_times) if imported_times else ""
    synced_at = user_settings.get_esi_orders_synced_at()

    summary = {
        "total_count": len(enriched),
        "buy_count": len(buy_orders),
        "sell_count": len(sell_orders),
        "total_value": total_value,
        "last_import_at": last_import_at,
        "esi_orders_synced_at": synced_at,
        "text": (
            "暂无挂单记录，可导入 Marketlogs 导出文件或同步 ESI 挂单"
            if not enriched
            else f"{len(enriched)} 笔挂单 · 卖单 {len(sell_orders)} · 买单 {len(buy_orders)} · 挂单总额 {total_value:,.2f} ISK"
            + (f" · 本次导入 {last_import_at}" if last_import_at else "")
        ),
    }
    return buy_orders, sell_orders, summary


# ════════════════════════════════════════════════════════════
#  路由定义
# ════════════════════════════════════════════════════════════


@router.get("/suggest")
def suggest_items(q: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """前缀匹配物品候选（非数字无前缀结果时回退包含匹配）、排除无用类别并同名去重。"""
    kw = q.strip()
    if not kw:
        return []
    cap = max(1, min(int(limit or 50), 200))
    db = get_db()

    rows = query_suggest_items(kw, db=db)
    if not rows and not kw.isdigit():
        like = f"%{kw}%"
        rows = db.query_all(
            "ref",
            f"SELECT type_id, en_name, zh_name FROM item "
            f"WHERE (en_name LIKE ? OR zh_name LIKE ?){_NOT_JUNK} "
            f"ORDER BY LENGTH(en_name), type_id LIMIT ?",
            (like, like, *_JUNK_CATEGORY_IDS, cap * 3),
        )

    deduped: list[tuple[int, str, str]] = []
    seen_names: set[str] = set()
    for row in rows:
        tid = int(row[0])
        en = str(row[1] or "")
        zh = str(row[2] or "")
        display = zh or en or str(tid)
        if display in seen_names:
            continue
        seen_names.add(display)
        deduped.append((tid, en, zh))
        if len(deduped) >= cap:
            break

    tids = [item[0] for item in deduped]
    vol_map: dict[int, float] = {}
    if tids:
        try:
            for r in db.query_by_ids(
                "ref",
                "SELECT type_id, volume FROM item WHERE type_id IN ({placeholders})",
                tids,
            ):
                vol_map[int(r["type_id"])] = float(r["volume"] or 0.0)
        except Exception:
            log.debug("读取候选物品体积失败", exc_info=True)

    result: list[dict[str, Any]] = []
    for tid, en, zh in deduped:
        display = zh or en or str(tid)
        result.append(
            {
                "type_id": tid,
                "zh_name": zh,
                "en_name": en,
                "name": display,
                "text": display,
                "query": display,
                "volume": vol_map.get(tid, 0.0),
                "icon_url": _icon_url(tid),
            }
        )
    return result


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
    except Exception:
        log.debug("读取钱包余额失败", exc_info=True)
        wallet_balance = 0.0

    include_corp = bool(user_settings.get_include_corp_wallet()) if corp_wallet is None else bool(corp_wallet)
    return {
        "range_key": range_key,
        "include_corp_wallet": include_corp,
        "corp_wallet_setting": bool(user_settings.get_include_corp_wallet()),
        "wallet_balance": wallet_balance,
        "occupancy": occupancy,
        "buy_orders": buy_orders,
        "sell_orders": sell_orders,
        "open_order_summary": open_order_summary,
        "asset_history": asset_history,
        "asset_baseline_date": str(baseline_row.get("date") or "") if baseline_row else "",
        "asset_series_meta": [{"key": k, "label": lbl, "color_token": tok} for k, lbl, tok in _ASSET_SERIES],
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
                "error": "没找到订单导出文件（默认目录 Documents\\EVE\\logs\\Marketlogs）",
                "changes": [],
            }
        source_name = Path(str(path)).name
        synced_at = user_settings.get_esi_orders_synced_at()
        if synced_at:
            try:
                file_ts = datetime.fromtimestamp(Path(str(path)).stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            except OSError:
                file_ts = ""
            if file_ts and file_ts < synced_at:
                return {
                    "ok": False,
                    "error": f"已跳过「{source_name}」：导出时间 {file_ts} 早于上次 ESI 同步 {synced_at}",
                    "changes": [],
                }
        try:
            raw_text = order_export.read_export_text(path)
        except OSError as exc:
            log.warning("读取订单导出文件失败 path=%s", path, exc_info=True)
            return {"ok": False, "error": f"读取订单导出文件失败：{exc}", "changes": []}

    if not raw_text.strip():
        return {"ok": False, "error": "未提供订单导出文本，也未启用 use_latest_export", "changes": []}

    parsed, unparsed = order_export.parse_order_export(raw_text)
    records = [query_dashboard_service.normalize_order(r) for r in parsed if isinstance(r, Mapping)]
    records = [r for r in records if int(r["order_id"])]
    if not records:
        return {
            "ok": False,
            "error": f"未解析出有效挂单（跳过 {int(unparsed)} 行）",
            "changes": [],
            "unparsed": int(unparsed),
        }

    _fill_station_names_inplace(records)
    query_dashboard_service.fill_type_names(records)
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

    imported_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    query_dashboard_service.write_orders(records, imported_at)

    outcome_map = {
        int(o["order_id"]): str(o.get("outcome") or "filled") for o in (req.outcomes or []) if o.get("order_id")
    }
    final_outcomes: list[dict[str, Any]] = []
    for c in changes:
        oid = int(c["order_id"])
        outcome = outcome_map.get(oid, "filled")
        final_outcomes.append(
            {
                "order_id": oid,
                "outcome": outcome,
                "is_buy": int(c["is_buy"]),
                "price": float(c["price"]),
                "volume": int(c["volume"]),
                "delta": float(c["delta"]) if outcome == "filled" else 0.0,
                "new_remain": c.get("new_remain"),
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
            return {"ok": False, "error": f"钱包余额「{req.amount_text}」不是有效金额"}
    else:
        source = "journal"
        parsed = wallet_import.parse_wallet_journal(req.raw_text)
        latest = wallet_import.latest_balance(parsed)
        if latest is None:
            return {
                "ok": False,
                "error": "未识别到有效的交易记录（请在游戏「钱包 → 交易记录」Ctrl+A/C 后粘贴）",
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
        report(0, 1, "正在从 ESI 同步角色钱包与挂单…")
        res = sync_all_characters_wallet_and_orders(
            include_corp=body.include_corp,
            progress_cb=report,
            should_stop=lambda: token.cancelled,
        )
        if res.get("ok"):
            publish_event("query_orders_updated", res)
        return res

    job = get_job_manager().submit(
        "esi_orders_sync",
        "ESI 同步钱包与挂单",
        _job,
        dedup_key="esi_orders_sync",
    )
    return {"ok": True, "job_id": job.id, "status": job.status}


@router.get("/item/{type_id}")
def get_item_detail(type_id: int, region: str = "Jita") -> dict[str, Any]:
    """返回单个物品四宫格详情：基础属性、5 大中心最新报价（含最优标识）、精炼/BOM 材料与 90 日历史。"""
    db = get_db()
    item = db.query_one("ref", "SELECT * FROM item WHERE type_id = ?", (type_id,))
    if not item:
        raise HTTPException(status_code=404, detail=f"未找到物品 type_id={type_id}")

    hub_prices, hub_summary = _build_hub_prices(type_id)
    target_rid = int(item_valuation_service.TRADE_HUB_IDS.get(region, _JITA_RID))
    if history_parquet_store.has_parquet_history():
        history = history_parquet_store.query_item_history(type_id, region_id=target_rid, days=90)
    else:
        history = [
            dict(r)
            for r in db.query_all(
                "mkt",
                "SELECT date, average, highest, lowest, volume, order_count FROM price_history "
                "WHERE type_id = ? AND region_id = ? ORDER BY date DESC LIMIT 90",
                (type_id, target_rid),
            )
        ]
        history.reverse()

    snap_map = item_valuation_service.get_price_snapshot([type_id], hub=region)
    snap = snap_map.get(type_id, {})
    try:
        mfg = item_valuation_service.evaluate_item_manufacturing(type_id, hub=region)
    except Exception:
        log.debug("物品制造评估失败 type_id=%s", type_id, exc_info=True)
        mfg = None

    refine_materials: list[dict[str, Any]] = []
    for tbl in ("reprocessing_materials", "type_materials", "inv_type_materials"):
        if _table_exists("ref", tbl):
            rows = [
                dict(r)
                for r in db.query_all(
                    "ref",
                    f"SELECT material_type_id, quantity FROM {tbl} WHERE type_id = ?",
                    (type_id,),
                )
            ]
            if rows:
                mtids = [int(r["material_type_id"]) for r in rows]
                mnames = {
                    int(m["type_id"]): (m["zh_name"] or m["en_name"] or str(m["type_id"]))
                    for m in db.query_by_ids(
                        "ref",
                        "SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
                        mtids,
                    )
                }
                mprices = item_valuation_service.get_price_snapshot(mtids, hub=region)
                for r in rows:
                    mtid = int(r["material_type_id"])
                    qty = int(r["quantity"] or 0)
                    mp = mprices.get(mtid, {})
                    sell_p = float(mp.get("sell_price") or 0.0)
                    buy_p = float(mp.get("buy_price") or 0.0)
                    refine_materials.append(
                        {
                            "type_id": mtid,
                            "name": mnames.get(mtid, str(mtid)),
                            "quantity": qty,
                            "sell_price": sell_p,
                            "buy_price": buy_p,
                            "sell_total": sell_p * qty,
                            "buy_total": buy_p * qty,
                            "icon_url": _icon_url(mtid),
                        }
                    )
            break

    bom_materials: list[dict[str, Any]] = []
    if _table_exists("bp", "blueprint_products") and _table_exists("bp", "blueprint_materials"):
        bp_row = db.query_one(
            "bp",
            "SELECT blueprint_type_id, quantity FROM blueprint_products WHERE product_type_id = ? AND activity = 'manufacturing' LIMIT 1",
            (type_id,),
        )
        if bp_row:
            bpid = int(bp_row["blueprint_type_id"])
            mrows = [
                dict(r)
                for r in db.query_all(
                    "bp",
                    "SELECT material_type_id, quantity FROM blueprint_materials WHERE blueprint_type_id = ? AND activity = 'manufacturing'",
                    (bpid,),
                )
            ]
            if mrows:
                mtids = [int(r["material_type_id"]) for r in mrows]
                mnames = {
                    int(m["type_id"]): (m["zh_name"] or m["en_name"] or str(m["type_id"]))
                    for m in db.query_by_ids(
                        "ref",
                        "SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
                        mtids,
                    )
                }
                mprices = item_valuation_service.get_price_snapshot(mtids, hub=region)
                for r in mrows:
                    mtid = int(r["material_type_id"])
                    qty = int(r["quantity"] or 0)
                    mp = mprices.get(mtid, {})
                    sell_p = float(mp.get("sell_price") or 0.0)
                    buy_p = float(mp.get("buy_price") or 0.0)
                    bom_materials.append(
                        {
                            "type_id": mtid,
                            "name": mnames.get(mtid, str(mtid)),
                            "quantity": qty,
                            "sell_price": sell_p,
                            "buy_price": buy_p,
                            "sell_total": sell_p * qty,
                            "buy_total": buy_p * qty,
                            "icon_url": _icon_url(mtid),
                        }
                    )

    item_dict = dict(item)
    item_dict["icon_url"] = _icon_url(type_id)
    return {
        "item": item_dict,
        "region": region,
        "price_snapshot": snap,
        "hub_prices": hub_prices,
        "hub_summary": hub_summary,
        "history": history,
        "manufacturing": mfg,
        "refine_materials": refine_materials,
        "bom_materials": bom_materials,
    }


@router.get("/item/{type_id}/orders")
async def get_item_live_orders(type_id: int, region: str = "Jita", force: bool = False) -> dict[str, Any]:
    """实时 10 档买卖 ESI 挂单（5 分钟内存缓存；离线或失败时优雅降级返回 ``ok: false``，不抛 500）。"""
    region_id = int(TRADE_HUB_IDS.get(region, _JITA_RID))
    cache_key = f"{int(type_id)}:{region_id}"
    now = time.time()

    if not force:
        with _order_cache_lock:
            cached = _order_book_cache.get(cache_key)
        if cached and now - cached[2] < _ORDER_CACHE_TTL_S:
            buy_orders, sell_orders, fetched_ts = cached
            best_buy = max((float(o["price"]) for o in buy_orders), default=0.0)
            best_sell = min((float(o["price"]) for o in sell_orders if float(o["price"]) > 0), default=0.0)
            return {
                "ok": True,
                "type_id": type_id,
                "region": region,
                "region_id": region_id,
                "source": "cache",
                "cached": True,
                "status": "订单数据已加载（5 分钟缓存）",
                "error": "",
                "fetched_at": datetime.fromtimestamp(fetched_ts).strftime("%Y-%m-%d %H:%M:%S"),
                "best_buy": best_buy,
                "best_sell": best_sell,
                "buy_orders": buy_orders,
                "sell_orders": sell_orders,
            }

    try:
        buy_orders, sell_orders = await _fetch_live_orders_async(int(type_id), region_id)
    except Exception as exc:
        log.warning("实时 ESI 订单拉取失败 type_id=%s region=%s", type_id, region, exc_info=True)
        return {
            "ok": False,
            "type_id": type_id,
            "region": region,
            "region_id": region_id,
            "source": "esi_error",
            "cached": False,
            "status": f"获取订单失败（已降级）：{exc}",
            "error": str(exc),
            "fetched_at": "",
            "best_buy": 0.0,
            "best_sell": 0.0,
            "buy_orders": [],
            "sell_orders": [],
        }

    with _order_cache_lock:
        _order_book_cache.set(cache_key, (buy_orders, sell_orders, now))

    best_buy = max((float(o["price"]) for o in buy_orders), default=0.0)
    best_sell = min((float(o["price"]) for o in sell_orders if float(o["price"]) > 0), default=0.0)
    has_orders = bool(buy_orders or sell_orders)
    return {
        "ok": True,
        "type_id": type_id,
        "region": region,
        "region_id": region_id,
        "source": "esi",
        "cached": False,
        "status": "实时订单数据已加载" if has_orders else "该物品当前无挂单",
        "error": "",
        "fetched_at": datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S"),
        "best_buy": best_buy,
        "best_sell": best_sell,
        "buy_orders": buy_orders,
        "sell_orders": sell_orders,
    }


@router.get("/item/{type_id}/refine")
def get_item_refine(
    type_id: int,
    region: str = "Jita",
    char_name: str = "",
    qty: int = Query(default=1, ge=1),
    facility: bool = False,
    station_eff: float | None = None,
) -> dict[str, Any]:
    """复用 ``RefiningService`` 计算精炼产出、产率、矿石技能说明与利润。"""
    svc = get_container().refining_service
    char_names = char_config_resolver.get_character_list()
    selected_char = char_name.strip() if char_name.strip() in char_names else (char_names[0] if char_names else "")
    skills: dict[str, Any] = {}
    if selected_char:
        try:
            skills = dict((char_config_resolver.resolve_char_config(char_name=selected_char) or {}).get("skills") or {})
        except Exception:
            log.debug("读取角色精炼技能失败 char=%s", selected_char, exc_info=True)

    try:
        ore_is_ore, ore_skill_name = svc.ore_skill_info(type_id)
    except Exception:
        log.warning("解析矿石专精技能失败 type_id=%s", type_id, exc_info=True)
        ore_is_ore, ore_skill_name = False, ""
    ore_skill_level = int(skills.get(ore_skill_name, 0) or 0) if ore_skill_name else 0

    yield_override: float | None = None
    if station_eff is not None and station_eff > 0:
        yield_override = station_eff / 100.0 if station_eff > 1.0 else station_eff

    result = svc.calc_value(
        type_id,
        quantity=qty,
        skills=skills,
        is_player_facility=facility,
        price_hub=region if region in TRADE_HUB_IDS else "Jita",
        yield_override=yield_override,
        ore_skill=ore_skill_level,
    )

    outputs = [
        {
            "type_id": int(o["type_id"]),
            "name": str(o["name"]),
            "qty": float(o["qty"]),
            "price": float(o["price"]),
            "total": float(o["total"]),
            "icon_url": _icon_url(int(o["type_id"])),
        }
        for o in (result.get("output") or [])
    ]

    if not ore_is_ore:
        ore_note = "矿石专精：非矿石物品，不适用"
    elif not ore_skill_name:
        ore_note = "矿石专精：该矿种未映射到处理技术（按 0 级计）"
    elif not ore_skill_level:
        ore_note = f"矿石专精：{ore_skill_name} 未填（按 0 级计）"
    else:
        ore_note = f"矿石专精：{ore_skill_name} {ore_skill_level} 级"

    refinable = bool(outputs)
    return {
        "type_id": type_id,
        "region": region,
        "char_name": selected_char,
        "char_names": char_names,
        "qty": qty,
        "facility": facility,
        "station_eff": station_eff,
        "refinable": refinable,
        "yield_rate": float(result.get("yield_rate") or 0.0),
        "yield_pct": round(float(result.get("yield_rate") or 0.0) * 100.0, 2),
        "input_value": float(result.get("input_value") or 0.0),
        "total_output_value": float(result.get("total_value") or 0.0),
        "total_profit": float(result.get("profit") or 0.0),
        "margin_pct": float(result.get("margin_pct") or 0.0),
        "ore_is_ore": ore_is_ore,
        "ore_skill_name": ore_skill_name,
        "ore_skill_level": ore_skill_level,
        "ore_note": ore_note if refinable else "",
        "outputs": outputs,
        "summary": (
            f"总计：产出 {float(result.get('total_value') or 0.0):,.2f} ISK / "
            f"投入 {float(result.get('input_value') or 0.0):,.2f} ISK / "
            f"利润 {float(result.get('profit') or 0.0):+,.2f} ISK"
            if refinable
            else "该物品不可精炼"
        ),
    }


@router.get("/item/{type_id}/materials")
def get_item_materials(
    type_id: int,
    region: str = "Jita",
    qty: int = Query(default=1, ge=1),
    bp_me: int = Query(default=0, ge=0, le=10),
) -> dict[str, Any]:
    """复用 ``bom_expander.get_flat_materials`` 计算买卖双价展平材料清单与总计。"""
    hub = region if region in TRADE_HUB_IDS else "Jita"
    try:
        sell_mats = get_flat_materials(type_id, quantity=qty, bp_me=bp_me, price_hub=hub, price_type="sell")
        buy_mats = get_flat_materials(type_id, quantity=qty, bp_me=bp_me, price_hub=hub, price_type="buy")
    except Exception:
        log.warning("BOM 材料展开失败 type_id=%s hub=%s", type_id, hub, exc_info=True)
        return {
            "type_id": type_id,
            "region": hub,
            "qty": qty,
            "bp_me": bp_me,
            "has_recipe": False,
            "materials": [],
            "sell_total": 0.0,
            "buy_total": 0.0,
            "summary": "该物品没有制造配方",
        }

    if sell_mats and all(int(m.get("type_id") or 0) == int(type_id) for m in sell_mats):
        return {
            "type_id": type_id,
            "region": hub,
            "qty": qty,
            "bp_me": bp_me,
            "has_recipe": False,
            "materials": [],
            "sell_total": 0.0,
            "buy_total": 0.0,
            "summary": "该物品没有制造配方（基础材料 / 无蓝图）",
        }

    buy_by_id = {int(m.get("type_id") or 0): m for m in buy_mats}
    materials: list[dict[str, Any]] = []
    for m in sell_mats:
        mtid = int(m.get("type_id") or 0)
        bm = buy_by_id.get(mtid, {})
        materials.append(
            {
                "type_id": mtid,
                "name": str(m.get("name") or ""),
                "total_qty": float(m.get("total_qty") or 0.0),
                "buy_price": float(bm.get("unit_price") or 0.0),
                "sell_price": float(m.get("unit_price") or 0.0),
                "buy_total": float(bm.get("subtotal") or 0.0),
                "sell_total": float(m.get("subtotal") or 0.0),
                "icon_url": _icon_url(mtid),
            }
        )

    sell_total = round(sum(float(m.get("subtotal") or 0.0) for m in sell_mats), 2)
    buy_total = round(sum(float(m.get("subtotal") or 0.0) for m in buy_mats), 2)
    return {
        "type_id": type_id,
        "region": hub,
        "qty": qty,
        "bp_me": bp_me,
        "has_recipe": bool(materials),
        "materials": materials,
        "sell_total": sell_total,
        "buy_total": buy_total,
        "summary": (
            f"共 {len(materials)} 种材料 · 合计（卖价）{sell_total:,.2f} ISK / 合计（买价）{buy_total:,.2f} ISK"
            if materials
            else "该物品没有制造配方（基础材料 / 无蓝图）"
        ),
    }


@router.get("/item/{type_id}/advice")
def get_item_market_advice(
    type_id: int,
    region: str = "Jita",
    trend_30d: float | None = None,
    broker_pct: float | None = None,
    sales_tax_pct: float | None = None,
    min_daily_volume: float = Query(default=10.0, ge=0.0),
) -> dict[str, Any]:
    """复用 ``market_advice_service.get_trade_advice`` 返回单品 1-tick 市场建议与 UI 指标卡。"""
    region_id = int(TRADE_HUB_IDS.get(region, market_advice_service.JITA_RID))
    raw = market_advice_service.get_trade_advice(
        type_id,
        region_id=region_id,
        trend_30d=trend_30d,
        broker_pct=broker_pct,
        sales_tax_pct=sales_tax_pct,
        min_daily_volume=min_daily_volume,
    )
    verdict = str(raw.get("verdict") or "")
    spread_pct = raw.get("spreadPct")
    fee_pct = raw.get("roundTripFeePct")
    day_vol = raw.get("dayVolume")
    order_vol = raw.get("orderVolume")
    turn_days = raw.get("turnDays")

    queue_text = "—"
    if order_vol is not None:
        queue_text = (
            f"{int(order_vol):,} 件" if turn_days is None else f"{int(order_vol):,} 件 ≈ {float(turn_days):,.1f} 天"
        )
    day_vol_text = "—"
    if day_vol is not None:
        fv = float(day_vol)
        day_vol_text = f"{int(fv):,}" if fv == int(fv) else f"{fv:,.2f}"

    return {
        **raw,
        "region": region,
        "region_id": region_id,
        "title": _ADVICE_TITLES.get(verdict, "—"),
        "token": _ADVICE_TOKENS.get(verdict, "TEXT_SECONDARY"),
        "metrics": [
            {"label": "价差（卖−买）", "value": "—" if spread_pct is None else f"{float(spread_pct):,.2f}%"},
            {"label": "来回费用（买+卖+税）", "value": "—" if fee_pct is None else f"{float(fee_pct):,.2f}%"},
            {"label": "近 7 天日均成交", "value": day_vol_text},
            {"label": "卖单队列", "value": queue_text},
        ],
    }


@router.get("/market-tree")
def get_market_tree(manufacturable_only: bool = False) -> dict[str, Any]:
    """返回市场分类树扁平深度优先节点（可选可制造子树与 5 类产物计数）。"""
    if manufacturable_only:
        repo = get_container().blueprint_repo
        raw_tree = repo.get_manufacturable_market_tree()
        nodes = _flatten_market_tree(raw_tree)
        cat_sets = _mfg_category_sets()
        all_ids = cat_sets["all"] | cat_sets["reaction"]
        prod_groups = repo.get_product_market_groups(all_ids)
        counts = _subtree_category_counts(nodes, prod_groups, cat_sets)
        for node in nodes:
            node["counts"] = counts.get(int(node["id"]), {})
        categories = [{"key": k, "label": lbl} for k, lbl in _MFG_CATEGORIES]
    else:
        raw_tree = market_browser_service.fetch_market_tree()
        nodes = _flatten_market_tree(raw_tree)
        categories = [{"key": k, "label": lbl} for k, lbl in _ALL_CATEGORIES]

    return {
        "manufacturable_only": manufacturable_only,
        "nodes": nodes,
        "count": len(nodes),
        "categories": categories,
    }


@router.get("/all-items")
def list_all_items(
    q: str = "",
    category: str = "",
    category_index: int | None = None,
    group_id: int | None = None,
    region: str = "Jita",
    limit: int = 500,
) -> dict[str, Any]:
    """查询全物品目录（支持市场树节点、7 大生产分类筛选与兼容中文 group_name，返回 7 列完整数据）。"""
    hub = region if region in TRADE_HUB_IDS else "Jita"
    region_id = int(TRADE_HUB_IDS[hub])
    cap = max(1, min(int(limit or 500), 2000))
    db = get_db()

    prod_cat_key = _resolve_prod_cat_key(category, category_index)
    use_group_name = bool(category.strip()) and not prod_cat_key

    if use_group_name:
        params: list[Any] = ["market_group_id IS NOT NULL"]
        bind: list[Any] = []
        if q.strip():
            like = f"%{q.strip()}%"
            params.append("(zh_name LIKE ? OR en_name LIKE ?)")
            bind.extend([like, like])
        params.append("zh_group_name = ?")
        bind.append(category.strip())
        sql = (
            "SELECT type_id, market_group_id, zh_name, en_name, zh_group_name AS group_name, "
            "zh_category_name AS category_name, volume "
            f"FROM item WHERE {' AND '.join(params)} ORDER BY zh_name LIMIT ?"
        )
        bind.append(cap)
        raw_rows = [dict(r) for r in db.query_all("ref", sql, tuple(bind))]
        tids = [int(r["type_id"]) for r in raw_rows]
        snap_map = get_container().market_repo.get_batch_market_snapshot(tids, region_id) if tids else {}
        items = []
        for r in raw_rows:
            tid = int(r["type_id"])
            sp = snap_map.get(tid, {})
            bp = sp.get("bp")
            sell = sp.get("sp")
            avg_p = ((float(bp or 0) + float(sell or 0)) / 2.0) if (bp and sell) else (bp or sell or 0.0)
            items.append(
                {
                    "type_id": tid,
                    "icon_url": _icon_url(tid),
                    "market_group_id": r.get("market_group_id"),
                    "zh_name": r.get("zh_name") or "",
                    "en_name": r.get("en_name") or "",
                    "buy_price": float(bp) if bp is not None else 0.0,
                    "sell_price": float(sell) if sell is not None else 0.0,
                    "avg_price": float(avg_p or 0.0),
                    "buy_volume": int(sp.get("bv") or 0),
                    "sell_volume": int(sp.get("sv") or 0),
                    "volume": float(r.get("volume") or 0.0),
                    "group_name": r.get("group_name") or "",
                    "category": r.get("group_name") or "",
                    "category_name": r.get("category_name") or "",
                }
            )
    else:
        if q.strip():
            raw_list = market_browser_service.search_items(q.strip(), region_id)
        elif group_id is not None:
            flat = _flatten_market_tree(market_browser_service.fetch_market_tree())
            gids = _subtree_group_ids(flat, int(group_id))
            raw_list = market_browser_service.fetch_items(gids, region_id, manufacturable_only=False)
        else:
            raw_list = market_browser_service.fetch_items(None, region_id, manufacturable_only=False)

        if prod_cat_key and prod_cat_key != "all" and raw_list:
            bp_repo = get_container().blueprint_repo
            if prod_cat_key == "unmanufacturable":
                bp_ids = bp_repo.get_all_blueprint_product_ids()
                raw_list = [r for r in raw_list if int(r["id"]) not in bp_ids]
            elif prod_cat_key == "t1_mfg":
                ids = bp_repo.get_t1_manufacturable_product_ids()
                raw_list = [r for r in raw_list if int(r["id"]) in ids]
            elif prod_cat_key == "t2_invention":
                ids = bp_repo.get_t2_manufacturable_product_ids()
                raw_list = [r for r in raw_list if int(r["id"]) in ids]
            elif prod_cat_key == "faction":
                ids = bp_repo.get_faction_manufacturable_product_ids()
                raw_list = [r for r in raw_list if int(r["id"]) in ids]
            elif prod_cat_key == "reaction":
                ids = set(bp_repo.get_all_product_ids("reaction"))
                raw_list = [r for r in raw_list if int(r["id"]) in ids]
            elif prod_cat_key == "planetary":
                pi_ids = get_container().item_repo.get_planetary_product_ids()
                raw_list = [r for r in raw_list if int(r["id"]) in pi_ids]

        raw_list = raw_list[:cap]
        tids = [int(r["id"]) for r in raw_list]
        meta_map: dict[int, dict[str, Any]] = {}
        if tids:
            try:
                for m in db.query_by_ids(
                    "ref",
                    "SELECT type_id, zh_group_name, zh_category_name FROM item WHERE type_id IN ({placeholders})",
                    tids,
                ):
                    meta_map[int(m["type_id"])] = dict(m)
            except Exception:
                log.debug("读取全物品分类元数据失败", exc_info=True)

        items = []
        for r in raw_list:
            tid = int(r["id"])
            meta = meta_map.get(tid, {})
            gname = str(meta.get("zh_group_name") or "")
            items.append(
                {
                    "type_id": tid,
                    "icon_url": _icon_url(tid),
                    "market_group_id": r.get("mg"),
                    "zh_name": r.get("z") or "",
                    "en_name": r.get("e") or "",
                    "buy_price": float(r["bp"]) if r.get("bp") is not None else 0.0,
                    "sell_price": float(r["sp"]) if r.get("sp") is not None else 0.0,
                    "avg_price": float(r["ap"]) if r.get("ap") is not None else 0.0,
                    "buy_volume": int(r.get("bv") or 0),
                    "sell_volume": int(r.get("sv") or 0),
                    "volume": float(r.get("v") or 0.0),
                    "group_name": gname,
                    "category": gname,
                    "category_name": str(meta.get("zh_category_name") or ""),
                }
            )

    cat_rows = db.query_all(
        "ref",
        "SELECT DISTINCT zh_group_name FROM item WHERE market_group_id IS NOT NULL "
        "AND zh_group_name IS NOT NULL AND zh_group_name != '' ORDER BY zh_group_name LIMIT 200",
    )
    group_categories = [str(r["zh_group_name"]) for r in cat_rows if r["zh_group_name"]]
    return {
        "items": items,
        "count": len(items),
        "region": hub,
        "production_category": prod_cat_key or "all",
        "production_categories": [{"key": k, "label": lbl} for k, lbl in _ALL_CATEGORIES],
        "categories": group_categories,
    }


@router.get("/manufacturable")
def list_manufacturable_get(
    q: str = "",
    group_id: int | None = None,
    category: str = "all",
    stock_filter: str = "all",
    sales_filter: str = "all",
    min_margin: float | None = None,
    hub: str = "Jita",
    char_name: str = "",
    tax: float = Query(default=0.0, ge=0.0, le=100.0),
    bp_me: int = Query(default=0, ge=0, le=10),
    bp_te: int = Query(default=0, ge=0, le=20),
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    """查询可制造清单 12 列（GET 简易版，支持市场树节点、5 维筛选与基础评分参数）。"""
    req = ManufacturableRequest(
        q=q,
        group_id=group_id,
        category=category,
        stock_filter=stock_filter,
        sales_filter=sales_filter,
        min_margin=min_margin,
        limit=limit,
        score_params=ScoreParams(hub=hub, char_name=char_name, tax=tax, bp_me=bp_me, bp_te=bp_te),
    )
    return _run_manufacturable_query(req)


@router.post("/manufacturable")
def list_manufacturable_post(req: ManufacturableRequest) -> dict[str, Any]:
    """查询可制造清单 12 列（POST 完整评分参数版）。"""
    return _run_manufacturable_query(req)


@router.post("/compare")
def compare_items(req: CompareRequest) -> dict[str, Any]:
    """多物品 3 模式对比（``manufacturing`` / ``trade`` / ``reaction``），同时返回 CSV 导出数据。"""
    raw_mode = (req.mode or "manufacturing").strip().lower()
    if raw_mode in ("mfg", "manufacturing"):
        mode = "manufacturing"
        cols = _COMPARE_COLS_MFG
    elif raw_mode == "trade":
        mode = "trade"
        cols = _COMPARE_COLS_TRADE
    elif raw_mode == "reaction":
        mode = "reaction"
        cols = _COMPARE_COLS_MFG
    else:
        raise HTTPException(status_code=400, detail=f"不支持的对比模式: {req.mode}")

    hub = req.hub if req.hub in TRADE_HUB_IDS else "Jita"
    buy_hub = req.buy_hub if (req.buy_hub and req.buy_hub in TRADE_HUB_IDS) else hub
    sell_hub = req.sell_hub if (req.sell_hub and req.sell_hub in TRADE_HUB_IDS) else hub
    char_cfg = char_config_resolver.get_character(req.char_name) if req.char_name else {}
    system_id = inventory_manager.get_default_mat_hangar_system_id()
    scoring = get_container().scoring_service()
    item_repo = get_container().item_repo

    seen: set[int] = set()
    rows: list[dict[str, Any]] = []
    for entry in req.items:
        tid = int(entry) if isinstance(entry, int) else int(entry.type_id)
        if tid <= 0 or tid in seen:
            continue
        seen.add(tid)
        name = (None if isinstance(entry, int) else entry.name) or item_repo.get_name(tid)
        row: dict[str, Any] = {"type_id": tid, "name": str(name), "icon_url": _icon_url(tid)}
        try:
            if mode == "manufacturing":
                r = scoring.calc_manufacturing_score(
                    tid,
                    char_cfg or {},
                    hub,
                    hub,
                    req.tax,
                    bp_me=req.me,
                    bp_te=req.te,
                    system_id=system_id,
                )
                hours = float(r.get("hours_per_run") or 1.0) or 1.0
                row.update(
                    {
                        "cost": r.get("cost_per_unit", 0),
                        "revenue": r.get("revenue_per_unit", 0),
                        "profit": r.get("profit_per_run", 0),
                        "margin": r.get("margin_pct", 0),
                        "score": r.get("score", 0),
                        "isk_per_hour": r.get("isk_per_hour", 0),
                        "runs_per_day": round(24.0 / hours, 2),
                        "status": str(r.get("status") or ""),
                    }
                )
            elif mode == "trade":
                r = scoring.calc_trade_score(
                    tid,
                    buy_hub,
                    sell_hub,
                    req.buy_side,
                    req.sell_side,
                    char_cfg or {},
                )
                row.update(
                    {
                        "buy_cost": r.get("buy_cost", 0),
                        "sell_revenue": r.get("sell_revenue", 0),
                        "gross_profit": r.get("gross_profit", 0),
                        "margin": r.get("margin_pct", 0),
                        "score": r.get("score", 0),
                        "profit_per_m3": r.get("profit_per_m3", 0),
                        "status": str(r.get("status") or ""),
                    }
                )
            else:
                r = scoring.calc_reaction_score(
                    tid,
                    char_cfg or {},
                    hub,
                    hub,
                    req.tax,
                    system_id=system_id,
                )
                hours = float(r.get("hours_per_run") or 1.0) or 1.0
                row.update(
                    {
                        "cost": r.get("cost_per_unit", 0),
                        "revenue": r.get("revenue_per_unit", 0),
                        "profit": r.get("profit_per_run", 0),
                        "margin": r.get("margin_pct", 0),
                        "score": r.get("score", 0),
                        "isk_per_hour": r.get("isk_per_hour", 0),
                        "runs_per_day": round(24.0 / hours, 2),
                        "status": str(r.get("status") or ""),
                    }
                )
        except Exception as exc:
            log.warning("对比计算失败 mode=%s type_id=%s", mode, tid, exc_info=True)
            row["status"] = f"错误: {exc}"
        rows.append(row)

    valid = [r for r in rows if not r.get("status")]
    best: dict[str, Any] | None = None
    if valid:
        metric_key = "gross_profit" if mode == "trade" else "profit"
        best = max(valid, key=lambda x: float(x.get(metric_key) or 0.0))

    csv_headers = [c[0] for c in cols]
    csv_rows: list[list[str]] = []
    for r in rows:
        line: list[str] = []
        for _title, _width, key in cols:
            val = r.get(key)
            if val is None:
                line.append("")
            elif isinstance(val, float):
                line.append(f"{val:.2f}")
            else:
                line.append(str(val))
        csv_rows.append(line)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(csv_headers)
    writer.writerows(csv_rows)

    return {
        "mode": mode,
        "hub": hub,
        "columns": [{"title": t, "width": w, "key": k} for t, w, k in cols],
        "rows": rows,
        "valid_count": len(valid),
        "best": best,
        "csv_headers": csv_headers,
        "csv_rows": csv_rows,
        "csv_text": buf.getvalue(),
    }
