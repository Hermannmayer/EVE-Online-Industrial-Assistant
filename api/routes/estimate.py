"""估价域 API：批量剪贴板解析估价（含人物技能精炼估值）、保留行内修改重算与批量入库。"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException

from core.constants import HUB_NAMES, TRADE_HUB_IDS
from core.container import get_container
from core.logger import log
from services.esi.char_config_resolver import load_all_data, resolve_char_config
from services.industry import industry_dialog_queries, plan_service
from services.infra import name_resolver, user_settings
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, get_event_bus
from services.infra.ui_data_service import search_item_by_name
from services.storage import inventory_manager

router = APIRouter()

_REFINE_MODES: tuple[str, str] = ("空间站", "玩家设施")
_PLAYER_FACILITY_TOKENS = frozenset(
    {
        "玩家设施",
        "player",
        "facility",
        "upwell",
        "player_facility",
        "tatara",
        "athanor",
        "citadel",
        "engineering_complex",
    }
)
_STRUCTURE_TYPES = frozenset({"citadel", "engineering_complex", "athanor", "tatara"})
_MULTI_SPACE_RE = re.compile(r" {2,}")
_QTY_FIRST_RE = re.compile(r"^(?P<qty>\d[\d,\s]*)\s*[x×]\s*(?P<name>.+?)$", re.IGNORECASE)
_QTY_LAST_CROSS_RE = re.compile(r"^(?P<name>.+?)\s*[x×]\s*(?P<qty>\d[\d,\s]*)$", re.IGNORECASE)
_NAME_QTY_TAIL_RE = re.compile(r"^(?P<name>.+?)\s+(?P<qty>\d[\d,]*)$")
_EFT_HEADER_RE = re.compile(r"^\[(?P<ship>[^,\]]+)(?:,\s*(?P<fit>[^\]]*))?\]$")
_EFT_LOW_EMPTY_RE = re.compile(r"^\[Empty .+ slot\]$", re.IGNORECASE)
_BPC_RE = re.compile(r"(?:蓝图拷贝|blueprint\s+copy|\bbpc\b|\(copy\)|（拷贝）)", re.IGNORECASE)
_BPO_RE = re.compile(r"(?:蓝图原本|蓝图原图|blueprint\s+original|\bbpo\b|\(original\)|（原图）)", re.IGNORECASE)
_BP_NAME_RE = re.compile(r"(?:蓝图|blueprint|配方|formula)", re.IGNORECASE)
_ME_RE = re.compile(r"(?:ME|材料研究|材料效率)\s*[:：]?\s*(\d{1,2})\s*%?", re.IGNORECASE)
_TE_RE = re.compile(r"(?:TE|时间研究|时间效率)\s*[:：]?\s*(\d{1,2})\s*%?", re.IGNORECASE)
_RUNS_RE = re.compile(r"(?:流程|Runs?|次数)\s*[:：]?\s*(\d[\d,]*)", re.IGNORECASE)
_WALLET_DATE_RE = re.compile(r"\d{4}[./-]\d{1,2}[./-]\d{1,2}")
_HANGAR_HEADER_TOKENS = frozenset(
    {
        "名称",
        "name",
        "item",
        "物品",
        "数量",
        "quantity",
        "qty",
        "组",
        "group",
        "类别",
        "category",
        "体积",
        "volume",
        "估价",
        "price",
    }
)
_VOLUME_KEYWORDS = ("m3", "m³", "星币", "isk")
_PORTION_COL_CACHE: dict[str, bool] = {}

#: EVE 舰船标准打包体积表（category_id=6，按 group_id 映射）。
_SHIP_PACKAGED_VOLUMES: dict[int, float] = {
    25: 2500.0,  # Frigate
    26: 10000.0,  # Cruiser
    27: 50000.0,  # Battleship
    28: 20000.0,  # Industrial / Hauler
    31: 500.0,  # Shuttle
    237: 2500.0,  # Corvette
    324: 2500.0,  # Assault Frigate
    358: 10000.0,  # Heavy Assault Cruiser
    380: 20000.0,  # Deep Space Transport
    419: 15000.0,  # Combat Battlecruiser
    420: 5000.0,  # Destroyer
    463: 3750.0,  # Mining Barge
    485: 1000000.0,  # Dreadnought
    513: 1000000.0,  # Freighter
    540: 15000.0,  # Command Ship
    541: 5000.0,  # Interdictor
    543: 3750.0,  # Exhumer
    547: 1000000.0,  # Carrier
    830: 2500.0,  # Covert Ops
    831: 2500.0,  # Interceptor
    832: 10000.0,  # Logistics
    833: 10000.0,  # Force Recon Ship
    893: 2500.0,  # Electronic Attack Ship
    894: 10000.0,  # Heavy Interdiction Cruiser
    898: 50000.0,  # Black Ops
    900: 50000.0,  # Marauder
    902: 1000000.0,  # Jump Freighter
    906: 10000.0,  # Combat Recon Ship
    941: 500000.0,  # Industrial Command Ship (Orca)
    963: 5000.0,  # Strategic Cruiser
    1022: 2500.0,  # Prototype Exploration Ship
    1201: 15000.0,  # Attack Battlecruiser
    1202: 20000.0,  # Blockade Runner
    1283: 2500.0,  # Expedition Frigate
    1305: 5000.0,  # Tactical Destroyer
    1527: 2500.0,  # Logistics Frigate
    1534: 5000.0,  # Command Destroyer
    1538: 1000000.0,  # Force Auxiliary
    1972: 10000.0,  # Flag Cruiser
}


def _fetch_ship_packaged_volumes(type_ids: list[int]) -> dict[int, float]:
    """查询舰船的打包体积；非舰船或未登记组返回空项，由调用方保留原体积。"""
    clean_ids = list(dict.fromkeys(int(t) for t in type_ids if int(t) > 0))
    if not clean_ids:
        return {}
    try:
        rows = get_container().db.query_by_ids(
            "ref",
            "SELECT type_id, category_id, group_id FROM item WHERE type_id IN ({placeholders})",
            clean_ids,
        )
    except Exception:
        log.debug("查询舰船打包体积失败，回退原始体积", exc_info=True)
        return {}
    out: dict[int, float] = {}
    for row in rows:
        if int(row["category_id"] or 0) == 6:
            pvol = _SHIP_PACKAGED_VOLUMES.get(int(row["group_id"] or 0))
            if pvol is not None:
                out[int(row["type_id"])] = pvol
    return out


def _parse_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value).replace(",", "").strip()))
    except (TypeError, ValueError):
        return default


def _parse_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return default


def _parse_opt_nonneg_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        val = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return val if val >= 0 else None


def _clean_number_token(token: str) -> str:
    return token.rstrip("*").replace(",", "").replace("\u00a0", "").replace(" ", "").strip()


def _is_header_row(parts: list[str]) -> bool:
    if len(parts) < 2:
        return False
    hits = 0
    for p in parts[:4]:
        tok = p.strip().lower().rstrip(":：")
        if tok in _HANGAR_HEADER_TOKENS:
            hits += 1
    return hits >= 2


def _extract_bp_attrs(line: str) -> tuple[bool, bool, int, int, int]:
    """提取 `(is_blueprint, is_bpc, me, te, runs)`。"""
    is_bpc = bool(_BPC_RE.search(line))
    is_bpo = bool(_BPO_RE.search(line))
    is_blueprint = is_bpc or is_bpo or bool(_BP_NAME_RE.search(line))
    m_me = _ME_RE.search(line)
    m_te = _TE_RE.search(line)
    m_runs = _RUNS_RE.search(line)
    me = max(0, min(10, int(m_me.group(1)))) if m_me else 0
    te = max(0, min(20, int(m_te.group(1)))) if m_te else 0
    runs = max(0, int(_clean_number_token(m_runs.group(1)))) if m_runs else 0
    return is_blueprint, is_bpc, me, te, runs


def _strip_bp_suffix(name: str) -> str:
    cleaned = _BPC_RE.sub("", name)
    cleaned = _BPO_RE.sub("", cleaned)
    cleaned = re.sub(r"\s*[-–—]\s*$", "", cleaned)
    cleaned = re.sub(r"\(\s*\)|（\s*）", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.rstrip("*").strip()


def _parse_single_name_qty(text: str) -> tuple[str, int, str]:
    single = text.strip()
    m_first = _QTY_FIRST_RE.match(single)
    if m_first:
        return m_first.group("name").rstrip("*").strip(), max(1, _parse_int(m_first.group("qty"), 1)), ""
    m_last = _QTY_LAST_CROSS_RE.match(single)
    if m_last:
        return m_last.group("name").rstrip("*").strip(), max(1, _parse_int(m_last.group("qty"), 1)), ""
    m_tail = _NAME_QTY_TAIL_RE.match(single)
    if m_tail:
        return (
            m_tail.group("name").rstrip("*").strip(),
            max(1, _parse_int(m_tail.group("qty"), 1)),
            single.rstrip("*").strip(),
        )
    return single.rstrip("*").strip(), 1, ""


def _parse_clipboard(text: str) -> tuple[list[dict[str, Any]], str]:
    """万能剪贴板解析：识别机库多列、合同详情、EFT 装配、货舰扫描/多买/BOM、钱包买入 6 类格式。

    返回 `(entries, source_format)`；`source_format` 取值为
    `"hangar" | "contract" | "eft" | "multibuy" | "wallet" | "mixed"`。
    """
    entries: list[dict[str, Any]] = []
    formats_seen: set[str] = set()
    lines = [raw.strip() for raw in text.strip().splitlines()]
    in_eft_block = False

    for line in lines:
        if not line:
            in_eft_block = False
            continue

        m_eft = _EFT_HEADER_RE.match(line)
        if m_eft:
            in_eft_block = True
            ship_name = m_eft.group("ship").strip()
            if ship_name:
                formats_seen.add("eft")
                entries.append(
                    {
                        "name": ship_name,
                        "qty": 1,
                        "raw_unsplit": "",
                        "clip_vol": 0.0,
                        "is_blueprint": False,
                        "is_bpc": False,
                        "me": 0,
                        "te": 0,
                        "runs": 0,
                        "source_format": "eft",
                    }
                )
            continue

        if _EFT_LOW_EMPTY_RE.match(line):
            in_eft_block = True
            continue

        if in_eft_block:
            if "\t" in line or _WALLET_DATE_RE.search(line) or _MULTI_SPACE_RE.search(line):
                in_eft_block = False
            else:
                segments = [seg.strip() for seg in line.split(",") if seg.strip()] if "," in line else [line]
                for seg in segments:
                    name, qty, raw_unsplit = _parse_single_name_qty(seg)
                    if name:
                        formats_seen.add("eft")
                        entries.append(
                            {
                                "name": name,
                                "qty": qty,
                                "raw_unsplit": raw_unsplit,
                                "clip_vol": 0.0,
                                "is_blueprint": False,
                                "is_bpc": False,
                                "me": 0,
                                "te": 0,
                                "runs": 0,
                                "source_format": "eft",
                            }
                        )
                continue

        if "\t" in line:
            parts = [p.strip() for p in line.split("\t") if p.strip()]
        else:
            parts = [p.strip() for p in _MULTI_SPACE_RE.split(line) if p.strip()]

        if not parts or _is_header_row(parts):
            continue

        is_blueprint, is_bpc, me, te, runs = _extract_bp_attrs(line)
        has_contract_hint = (
            is_bpc or bool(_BPO_RE.search(line)) or bool(_ME_RE.search(line)) or bool(_RUNS_RE.search(line))
        )
        has_wallet_hint = bool(_WALLET_DATE_RE.search(line)) and any(kw in line.lower() for kw in ("isk", "星币"))

        if len(parts) == 1:
            single = parts[0].strip()
            name, qty, raw_unsplit = _parse_single_name_qty(single)
            if has_contract_hint:
                name = _strip_bp_suffix(name)
                raw_unsplit = ""
                row_fmt = "contract"
            else:
                row_fmt = "multibuy"
            if name:
                formats_seen.add(row_fmt)
                entries.append(
                    {
                        "name": name,
                        "qty": qty,
                        "raw_unsplit": raw_unsplit,
                        "clip_vol": 0.0,
                        "is_blueprint": is_blueprint,
                        "is_bpc": is_bpc,
                        "me": me,
                        "te": te,
                        "runs": runs,
                        "source_format": row_fmt,
                    }
                )
            continue

        if has_wallet_hint:
            row_fmt = "wallet"
            # 跳过首列日期时间，定位物品名与整数数量
            name = ""
            qty = 1
            for p in parts:
                if _WALLET_DATE_RE.search(p):
                    continue
                if any(kw in p.lower() for kw in _VOLUME_KEYWORDS):
                    continue
                tok = _clean_number_token(p)
                if tok.isdigit() and name:
                    qty = max(1, int(tok))
                    break
                if not name and not re.fullmatch(r"[\d.,\-+]+", p.replace(" ", "")):
                    name = p.rstrip("*").strip()
        else:
            row_fmt = "contract" if has_contract_hint else "hangar"
            name = parts[0].rstrip("*").strip()
            qty = 1
            for p in parts[1:]:
                lower = p.lower()
                if any(kw in lower for kw in _VOLUME_KEYWORDS):
                    continue
                if _BPC_RE.search(p) or _BPO_RE.search(p) or _ME_RE.search(p) or _TE_RE.search(p) or _RUNS_RE.search(p):
                    continue
                token = _clean_number_token(p)
                try:
                    if token and "." not in token:
                        qty = max(1, int(token))
                        break
                except ValueError:
                    continue

        clip_vol = 0.0
        for p in parts[1:]:
            lower = p.lower()
            if "m3" in lower or "m³" in p:
                vol_token = _clean_number_token(p.replace("m3", "").replace("m³", "").replace("M3", ""))
                try:
                    clip_vol = max(0.0, float(vol_token))
                except ValueError:
                    log.debug("估价剪贴板体积字段解析失败 token=%r", p)
                break

        if has_contract_hint:
            name = _strip_bp_suffix(name)

        if name:
            formats_seen.add(row_fmt)
            entries.append(
                {
                    "name": name,
                    "qty": qty,
                    "clip_vol": clip_vol,
                    "is_blueprint": is_blueprint,
                    "is_bpc": is_bpc,
                    "me": me,
                    "te": te,
                    "runs": runs,
                    "source_format": row_fmt,
                }
            )

    if not formats_seen:
        source_format = "hangar"
    elif len(formats_seen) == 1:
        source_format = next(iter(formats_seen))
    else:
        source_format = "mixed"
    return entries, source_format


def _resolve_hub_and_region(payload: dict[str, Any]) -> tuple[str, int]:
    """解析贸易中心与星域 ID（优先 hub/region，其次 region_id；默认 Jita）。"""
    raw_hub = str(payload.get("hub") or payload.get("region") or "").strip()
    raw_rid = payload.get("region_id")
    parsed_rid = _parse_int(raw_rid, 0) if raw_rid is not None and raw_rid != "" else 0

    if raw_hub and raw_hub in TRADE_HUB_IDS:
        hub = raw_hub
        rid = parsed_rid if parsed_rid > 0 else int(TRADE_HUB_IDS[hub])
        return hub, rid

    if parsed_rid > 0:
        hub = HUB_NAMES.get(parsed_rid, "Jita")
        return hub, parsed_rid

    return "Jita", int(TRADE_HUB_IDS["Jita"])


def _resolve_discount(payload: dict[str, Any]) -> float:
    raw_disc = payload.get("discount")
    disc = _parse_float(raw_disc, 1.0) if raw_disc is not None and raw_disc != "" else 1.0
    return max(0.01, min(10.0, disc))


def _resolve_char_skills(char_name_raw: Any) -> tuple[str, list[str], dict[str, int]]:
    """读取人物列表与指定/默认人物的真实技能表；未配置技能返回空 dict（按 0 级算）。"""
    try:
        all_data = load_all_data()
    except Exception:
        log.warning("估价读取角色配置失败", exc_info=True)
        return "", [], {}

    names = list((all_data.get("characters") or {}).keys())
    current = str(all_data.get("current") or "")
    default_char = current if current in names else (names[0] if names else "")
    requested = str(char_name_raw or "").strip()
    active = requested if requested in names else default_char
    if not active:
        return "", names, {}

    try:
        cfg = resolve_char_config(char_name=active)
    except Exception:
        log.warning("估价解析人物技能失败 char=%s", active, exc_info=True)
        return active, names, {}

    skills = cfg.get("skills") if isinstance(cfg, dict) else None
    clean_skills = dict(skills) if isinstance(skills, dict) else {}
    return active, names, clean_skills


def _resolve_refine_params(payload: dict[str, Any]) -> dict[str, Any]:
    """解析精炼场地/设施/产率覆写参数（不把旧版默认 `refine_rate` 当作技能覆写）。"""
    raw_flag = payload.get("is_player_facility")
    raw_mode = payload.get("facility", payload.get("mode", payload.get("refine_mode")))
    structure_type_raw = str(payload.get("structure_type") or "").strip().lower() or None

    if isinstance(raw_flag, bool):
        is_player_facility = raw_flag
    elif isinstance(raw_mode, bool):
        is_player_facility = raw_mode
    else:
        token = str(raw_mode or "").strip().lower()
        is_player_facility = token in _PLAYER_FACILITY_TOKENS
        if structure_type_raw is None and token in _STRUCTURE_TYPES:
            structure_type_raw = token

    if structure_type_raw is not None and structure_type_raw not in _STRUCTURE_TYPES:
        structure_type_raw = None

    raw_override = payload.get("yield_override", payload.get("station_eff"))
    yield_override: float | None = None
    if raw_override is not None and raw_override != "":
        cand = _parse_float(raw_override, -1.0)
        if 0.0 < cand <= 1.0:
            yield_override = cand

    security_mult = max(0.0, _parse_float(payload.get("security_mult"), 0.0))
    rig_mult = max(0.0, _parse_float(payload.get("rig_mult"), 0.0))
    implant_bonus = max(0.0, _parse_float(payload.get("implant_bonus"), 0.0))

    return {
        "is_player_facility": is_player_facility,
        "refine_mode": _REFINE_MODES[1] if is_player_facility else _REFINE_MODES[0],
        "structure_type": structure_type_raw,
        "yield_override": yield_override,
        "security_mult": security_mult,
        "rig_mult": rig_mult,
        "implant_bonus": implant_bonus,
    }


def _lookup_region_price_strict(type_id: int, price_type: str, region_id: int) -> float | None:
    col = "buy_price" if price_type == "buy" else "sell_price"
    row = get_container().db.query_one(
        "mkt",
        f"SELECT {col} FROM market_prices WHERE type_id = ? AND region_id = ? AND {col} > 0 "
        "ORDER BY fetch_time DESC LIMIT 1",
        (type_id, region_id),
    )
    if row and row[0] is not None and float(row[0]) > 0:
        return float(row[0])
    return None


def _lookup_prices(type_id: int, hub: str, region_id: int) -> tuple[float, float]:
    """查询指定中心/星域的原始卖价与买价，缺价时按 QML `PricingService.get_price` 跨星域回退。"""
    pricing = get_container().pricing_service
    hub_rid = int(TRADE_HUB_IDS.get(hub, 0))
    try:
        if region_id > 0 and region_id != hub_rid:
            sell_p = _lookup_region_price_strict(type_id, "sell", region_id)
            buy_p = _lookup_region_price_strict(type_id, "buy", region_id)
            if sell_p is None:
                sell_p = pricing.get_price(type_id, "sell", None)
            if buy_p is None:
                buy_p = pricing.get_price(type_id, "buy", None)
        else:
            sell_p = pricing.get_price(type_id, "sell", hub)
            buy_p = pricing.get_price(type_id, "buy", hub)
    except Exception:
        log.warning("估价获取市场价格失败 type_id=%s hub=%s region_id=%s", type_id, hub, region_id, exc_info=True)
        return 0.0, 0.0
    return float(sell_p or 0.0), float(buy_p or 0.0)


def _has_portion_size_column() -> bool:
    """检测当前 ref 库 `item` 表是否包含 `portion_size` 列（按库文件路径缓存，避免跨测试污染）。"""
    db = get_container().db
    try:
        conn = db.direct_connect("ref")
        try:
            db_list = conn.execute("PRAGMA database_list").fetchall()
            cache_key = str(db_list[0][2]) if db_list else "ref"
            if cache_key in _PORTION_COL_CACHE:
                return _PORTION_COL_CACHE[cache_key]
            cols = conn.execute("PRAGMA table_info(item)").fetchall()
            has_col = any(str(col[1]).lower() == "portion_size" for col in cols)
            _PORTION_COL_CACHE[cache_key] = has_col
            return has_col
        finally:
            conn.close()
    except Exception:
        log.debug("检测 item.portion_size 列失败，默认回落 1", exc_info=True)
        return False


def _fetch_portion_sizes(type_ids: list[int]) -> dict[int, int]:
    """批量读取物品的 `portion_size`；若 ref 库缺少该列或查询异常则返回空字典（调用方默认 1）。"""
    clean_ids = list(dict.fromkeys(int(t) for t in type_ids if int(t) > 0))
    if not clean_ids or not _has_portion_size_column():
        return {}
    try:
        rows = get_container().db.query_by_ids(
            "ref",
            "SELECT type_id, portion_size FROM item WHERE type_id IN ({placeholders})",
            clean_ids,
        )
    except Exception:
        log.warning("查询 item.portion_size 失败，默认回落 1", exc_info=True)
        return {}
    out: dict[int, int] = {}
    for row in rows:
        tid = int(row["type_id"])
        raw_ps = row["portion_size"]
        out[tid] = max(1, int(raw_ps)) if raw_ps else 1
    return out


def _calc_blueprint_mfg_metrics(
    type_id: int,
    *,
    me: int,
    te: int,
    runs: int,
    hub: str,
    char_name: str,
) -> tuple[float | None, float | None]:
    """为蓝图行估算制造成本与预计利润；找不到制造产物或缺少价格数据时返回 `(None, None)`。"""
    try:
        bp_prod = get_container().db.query_one(
            "bp",
            "SELECT product_type_id FROM blueprint_products WHERE blueprint_type_id = ? AND activity = 'manufacturing' LIMIT 1",
            (int(type_id),),
        )
        if not bp_prod or not bp_prod[0]:
            return None, None
        product_tid = int(bp_prod[0])
        ps = user_settings.get_price_settings()
        eff_runs = max(1, int(runs or 1))
        metrics = plan_service.calculate_plan_metrics(
            {
                "product_type_id": product_tid,
                "runs": eff_runs,
                "parallels": 1,
                "me": me,
                "te": te,
                "mat_hub": hub or ps.get("mat_hub") or "Jita",
                "sell_hub": hub or ps.get("prod_hub") or "Jita",
                "char_name": char_name,
            },
            char_name=char_name,
            mat_price_type=str(ps.get("mat_price_type") or "tiered"),
            prod_price_type=str(ps.get("prod_price_type") or "sell"),
            mat_mult=float(ps.get("mat_mult") or 1.0),
            prod_mult=float(ps.get("prod_mult") or 1.0),
        )
        if not isinstance(metrics, dict):
            return None, None
        raw_cost = metrics.get("material_cost", metrics.get("total_cost"))
        raw_profit = metrics.get("profit", metrics.get("net_profit"))
        mfg_cost = round(float(raw_cost), 2) if raw_cost is not None else None
        mfg_profit = round(float(raw_profit), 2) if raw_profit is not None else None
        return mfg_cost, mfg_profit
    except Exception:
        log.debug("估价计算蓝图制造利润失败 bp_tid=%s", type_id, exc_info=True)
        return None, None


def _calc_row_refine(
    type_id: int,
    qty: int,
    *,
    discount: float,
    hub: str,
    skills: dict[str, int],
    refine_params: dict[str, Any],
) -> tuple[float | None, float | None, bool, str, bool]:
    """调用 `RefiningService.ore_skill_info` + `calc_value` 计算单行精炼估值。

    返回 `(refine_value, refine_yield, is_ore, ore_skill_name, failed)`；
    不可精炼或计算失败时 `refine_value` 为 `None`（区分于数值 0）。
    """
    svc = get_container().refining_service
    try:
        is_ore, skill_name = svc.ore_skill_info(type_id)
        ore_skill = int(skills.get(skill_name, 0) or 0) if skill_name else 0
        result = svc.calc_value(
            type_id,
            quantity=qty,
            skills=skills,
            is_player_facility=refine_params["is_player_facility"],
            structure_type=refine_params["structure_type"],
            security_mult=refine_params["security_mult"],
            rig_mult=refine_params["rig_mult"],
            price_hub=hub,
            yield_override=refine_params["yield_override"],
            ore_skill=ore_skill,
            implant_bonus=refine_params["implant_bonus"],
        )
    except Exception:
        log.warning("精炼价值计算失败 type_id=%s qty=%s", type_id, qty, exc_info=True)
        return None, None, False, "", True

    if not result.get("output"):
        return None, None, is_ore, skill_name, False
    refine_val = round(float(result.get("total_value") or 0.0) * discount, 2)
    refine_yield = float(result["yield_rate"]) if result.get("yield_rate") is not None else None
    return refine_val, refine_yield, is_ore, skill_name, False


def _build_totals(rows: list[dict[str, Any]], *, only_selected: bool = False) -> dict[str, Any]:
    """按 QML 口径汇总体积、卖/买/均价与精炼价值，同时提供短名与 `total_*` 字段。"""
    target = [r for r in rows if (not only_selected or (r.get("selected") and r.get("matched")))]
    total_volume = round(sum(float(r.get("volume") or 0.0) for r in target), 2)
    total_sell = sum(float(r.get("sell_total") or 0.0) for r in target)
    total_buy = sum(float(r.get("buy_total") or 0.0) for r in target)
    total_avg = (total_sell + total_buy) / 2.0 if (total_sell or total_buy) else 0.0
    refinable_vals = [float(r["refine_value"]) for r in target if r.get("refine_value") is not None]
    total_refine = round(sum(refinable_vals), 2)
    matched_count = sum(1 for r in target if r.get("matched"))
    unmatched_count = sum(1 for r in target if not r.get("matched"))
    return {
        "volume": total_volume,
        "sell": total_sell,
        "buy": total_buy,
        "avg": total_avg,
        "refine": total_refine,
        "total_volume": total_volume,
        "total_sell": total_sell,
        "total_buy": total_buy,
        "total_avg": total_avg,
        "total_refine": total_refine,
        "row_count": len(target),
        "matched_count": matched_count,
        "unmatched_count": unmatched_count,
        "refinable_count": len(refinable_vals),
    }


def _compute_row_metrics(
    *,
    row_index: int,
    type_id: int | None,
    name: str,
    raw_name: str,
    en_name: str,
    qty: int,
    unit_volume: float,
    portion_size: int,
    sell_price: float,
    buy_price: float,
    discount: float,
    custom_price: float | None,
    me: int,
    te: int,
    selected: bool,
    hub: str,
    skills: dict[str, int],
    refine_params: dict[str, Any],
    char_name: str = "",
    is_blueprint: bool = False,
    is_bpc: bool = False,
    runs: int = 0,
    merged_count: int = 1,
    source_format: str = "hangar",
) -> tuple[dict[str, Any], bool]:
    """构建标准估价行字典，并返回 `(row_dict, refine_failed)`。"""
    matched = type_id is not None and type_id > 0
    safe_qty = max(1, int(qty))
    safe_portion = max(1, int(portion_size))
    safe_me = max(0, min(10, int(me)))
    safe_te = max(0, min(20, int(te)))
    safe_vol_unit = max(0.0, float(unit_volume))
    volume = round(safe_vol_unit * safe_qty, 2)

    sell_unit = sell_price * discount if matched else 0.0
    buy_unit = buy_price * discount if matched else 0.0
    avg_unit = (sell_unit + buy_unit) / 2.0 if (sell_unit or buy_unit) else 0.0
    unit_price = custom_price if custom_price is not None else sell_unit

    sell_total = sell_unit * safe_qty
    buy_total = buy_unit * safe_qty
    avg_total = (sell_total + buy_total) / 2.0 if (sell_total or buy_total) else 0.0
    custom_total = (custom_price * safe_qty) if custom_price is not None else None

    refine_value: float | None = None
    refine_yield: float | None = None
    is_ore = False
    ore_skill_name = ""
    refine_failed = False
    refine_batches = (safe_qty // safe_portion) if matched else 0

    if matched and type_id is not None:
        refine_value, refine_yield, is_ore, ore_skill_name, refine_failed = _calc_row_refine(
            type_id,
            safe_qty,
            discount=discount,
            hub=hub,
            skills=skills,
            refine_params=refine_params,
        )

    mfg_cost: float | None = None
    mfg_profit: float | None = None
    if matched and type_id is not None and is_blueprint:
        mfg_cost, mfg_profit = _calc_blueprint_mfg_metrics(
            type_id,
            me=safe_me,
            te=safe_te,
            runs=max(1, int(runs or 1)),
            hub=hub,
            char_name=char_name,
        )

    row: dict[str, Any] = {
        "row_index": row_index,
        "matched": matched,
        "selected": bool(selected) if matched else False,
        "type_id": type_id if matched else None,
        "name": name,
        "raw_name": raw_name,
        "en_name": en_name,
        "qty": safe_qty,
        "_volume": safe_vol_unit,
        "unit_volume": safe_vol_unit,
        "volume": volume,
        "portion_size": safe_portion,
        "refine_batches": refine_batches,
        "sell_price": sell_price if matched else 0.0,
        "buy_price": buy_price if matched else 0.0,
        "unit_price": unit_price,
        "sell_unit": sell_unit,
        "buy_unit": buy_unit,
        "avg_unit": avg_unit,
        "sell_total": sell_total,
        "buy_total": buy_total,
        "avg_total": avg_total,
        "custom_price": custom_price,
        "custom_total": custom_total,
        "refine_value": refine_value,
        "refine_yield": refine_yield,
        "is_ore": is_ore,
        "ore_skill_name": ore_skill_name,
        "me": safe_me,
        "te": safe_te,
        "bp_me": safe_me,
        "bp_te": safe_te,
        "is_blueprint": bool(is_blueprint),
        "is_bpc": bool(is_bpc),
        "runs": max(0, int(runs)),
        "merged_count": max(1, int(merged_count)),
        "source_format": source_format,
        "mfg_cost": mfg_cost,
        "mfg_profit": mfg_profit,
    }
    return row, refine_failed


def _empty_response(
    *,
    hub: str,
    region_id: int,
    discount: float,
    char_name: str,
    characters: list[str],
    refine_params: dict[str, Any],
    source_format: str = "hangar",
) -> dict[str, Any]:
    empty_totals = _build_totals([])
    return {
        "hub": hub,
        "region": hub,
        "region_id": region_id,
        "discount": discount,
        "char_name": char_name,
        "characters": characters,
        "refine_mode": refine_params["refine_mode"],
        "is_player_facility": refine_params["is_player_facility"],
        "refine_failed": 0,
        "source_format": source_format,
        "merged_groups": 0,
        "items": [],
        "unmatched": [],
        "totals": empty_totals,
        "selected_totals": empty_totals,
    }


@router.post("/parse")
def parse_and_estimate(payload: dict[str, Any]) -> dict[str, Any]:
    """解析剪贴板物品清单并按 QML 口径返回全部行（含未匹配行）、精炼估值、蓝图利润与汇总。"""
    text = str(payload.get("text") or "")
    hub, region_id = _resolve_hub_and_region(payload)
    discount = _resolve_discount(payload)
    char_name, characters, skills = _resolve_char_skills(payload.get("char_name"))
    refine_params = _resolve_refine_params(payload)

    parsed, source_format = _parse_clipboard(text)
    if not parsed:
        return _empty_response(
            hub=hub,
            region_id=region_id,
            discount=discount,
            char_name=char_name,
            characters=characters,
            refine_params=refine_params,
            source_format=source_format,
        )

    db = get_container().db
    merged_buckets: dict[tuple[Any, ...], dict[str, Any]] = {}
    matched_tids: list[int] = []
    for entry in parsed:
        raw_name = str(entry["name"])
        entry_qty = max(1, int(entry["qty"]))
        raw_unsplit = str(entry.get("raw_unsplit") or "")
        item = None
        if raw_unsplit:
            full_hit = search_item_by_name(raw_unsplit, db=db)
            if full_hit is not None and full_hit.get("type_id"):
                item = full_hit
                raw_name = raw_unsplit
                entry_qty = 1
        if item is None:
            item = search_item_by_name(raw_name, db=db)
        tid = int(item["type_id"]) if (item is not None and item.get("type_id")) else None
        if tid is not None:
            matched_tids.append(tid)
        is_bpc = bool(entry.get("is_bpc"))
        is_bp = bool(entry.get("is_blueprint")) or is_bpc
        me = int(entry.get("me") or 0)
        te = int(entry.get("te") or 0)
        runs = int(entry.get("runs") or 0)
        entry_unit_vol = (float(entry.get("clip_vol") or 0.0) / entry_qty) if entry.get("clip_vol") else 0.0
        dedupe_key: tuple[Any, ...] = (
            ("id", tid, is_bp, is_bpc, me, te, runs)
            if tid is not None
            else ("raw", raw_name.strip().lower(), is_bp, is_bpc, me, te, runs)
        )
        bucket = merged_buckets.get(dedupe_key)
        if bucket is None:
            merged_buckets[dedupe_key] = {
                "item": item,
                "raw_name": raw_name,
                "qty": entry_qty,
                "unit_clip_vol": entry_unit_vol,
                "is_blueprint": is_bp,
                "is_bpc": is_bpc,
                "me": me,
                "te": te,
                "runs": runs,
                "merged_count": 1,
                "source_format": str(entry.get("source_format") or source_format),
            }
        else:
            bucket["qty"] += entry_qty
            bucket["merged_count"] += 1
            if not bucket["unit_clip_vol"] and entry_unit_vol:
                bucket["unit_clip_vol"] = entry_unit_vol

    merged_list = list(merged_buckets.values())
    merged_groups = sum(1 for b in merged_list if b["merged_count"] > 1)

    portion_map = _fetch_portion_sizes(matched_tids)
    ship_pvol_map = _fetch_ship_packaged_volumes(matched_tids)
    price_cache: dict[int, tuple[float, float]] = {}
    for tid in dict.fromkeys(matched_tids):
        price_cache[tid] = _lookup_prices(tid, hub, region_id)

    rows: list[dict[str, Any]] = []
    unmatched: list[str] = []
    refine_failed = 0

    for idx, bucket in enumerate(merged_list):
        item = bucket["item"]
        raw_name = bucket["raw_name"]
        qty = int(bucket["qty"])
        unit_clip_vol = float(bucket["unit_clip_vol"])
        is_bp = bool(bucket["is_blueprint"])
        is_bpc = bool(bucket["is_bpc"])
        me = int(bucket["me"])
        te = int(bucket["te"])
        runs = int(bucket["runs"])
        merged_count = int(bucket["merged_count"])
        row_fmt = str(bucket["source_format"])

        if item is None or not item.get("type_id"):
            unmatched.append(raw_name)
            row, _ = _compute_row_metrics(
                row_index=idx,
                type_id=None,
                name=raw_name,
                raw_name=raw_name,
                en_name="",
                qty=qty,
                unit_volume=unit_clip_vol,
                portion_size=1,
                sell_price=0.0,
                buy_price=0.0,
                discount=discount,
                custom_price=None,
                me=me,
                te=te,
                selected=False,
                hub=hub,
                skills=skills,
                refine_params=refine_params,
                char_name=char_name,
                is_blueprint=is_bp,
                is_bpc=is_bpc,
                runs=runs,
                merged_count=merged_count,
                source_format=row_fmt,
            )
            rows.append(row)
            continue

        tid = int(item["type_id"])
        sell_p, buy_p = price_cache.get(tid, (0.0, 0.0))
        display_name = name_resolver.pick_item_name(item.get("zh_name"), item.get("en_name")) or raw_name
        en_name = str(item.get("en_name") or "")
        unit_vol = ship_pvol_map.get(tid, float(item.get("volume") or 0.0))
        portion_size = portion_map.get(tid, 1)
        if not is_bp and ("蓝图" in display_name or "blueprint" in en_name.lower()):
            is_bp = True

        row, failed = _compute_row_metrics(
            row_index=idx,
            type_id=tid,
            name=display_name,
            raw_name=raw_name,
            en_name=en_name,
            qty=qty,
            unit_volume=unit_vol,
            portion_size=portion_size,
            sell_price=sell_p,
            buy_price=buy_p,
            discount=discount,
            custom_price=None,
            me=me,
            te=te,
            selected=True,
            hub=hub,
            skills=skills,
            refine_params=refine_params,
            char_name=char_name,
            is_blueprint=is_bp,
            is_bpc=is_bpc,
            runs=runs,
            merged_count=merged_count,
            source_format=row_fmt,
        )
        if failed:
            refine_failed += 1
        rows.append(row)

    return {
        "hub": hub,
        "region": hub,
        "region_id": region_id,
        "discount": discount,
        "char_name": char_name,
        "characters": characters,
        "refine_mode": refine_params["refine_mode"],
        "is_player_facility": refine_params["is_player_facility"],
        "refine_failed": refine_failed,
        "source_format": source_format,
        "merged_groups": merged_groups,
        "items": rows,
        "unmatched": unmatched,
        "totals": _build_totals(rows),
        "selected_totals": _build_totals(rows, only_selected=True),
    }


@router.post("/recalc")
def recalc_estimate(payload: dict[str, Any]) -> dict[str, Any]:
    """保留当前表格行内修改（qty/me/te/custom_price/selected 等，按 row_index 定位）并重算全部估值与合计。"""
    raw_rows = payload.get("items")
    if raw_rows is None:
        raw_rows = payload.get("rows")
    if not isinstance(raw_rows, list):
        raise HTTPException(status_code=400, detail="items 必须为数组")

    hub, region_id = _resolve_hub_and_region(payload)
    discount = _resolve_discount(payload)
    char_name, characters, skills = _resolve_char_skills(payload.get("char_name"))
    refine_params = _resolve_refine_params(payload)
    refresh_prices = bool(payload.get("refresh_prices", True))

    if not raw_rows:
        return _empty_response(
            hub=hub,
            region_id=region_id,
            discount=discount,
            char_name=char_name,
            characters=characters,
            refine_params=refine_params,
        )

    matched_tids: list[int] = []
    for entry in raw_rows:
        if isinstance(entry, dict):
            entry_tid = _parse_int(entry.get("type_id"), 0)
            if entry_tid > 0 and entry.get("matched", True) is not False:
                matched_tids.append(entry_tid)

    portion_map = _fetch_portion_sizes(matched_tids)
    price_cache: dict[int, tuple[float, float]] = {}
    if refresh_prices:
        for tid in dict.fromkeys(matched_tids):
            price_cache[tid] = _lookup_prices(tid, hub, region_id)

    rows: list[dict[str, Any]] = []
    unmatched: list[str] = []
    used_indices: set[int] = set()
    next_auto_idx = 0
    refine_failed = 0

    for entry in raw_rows:
        if not isinstance(entry, dict):
            continue
        raw_idx = entry.get("row_index")
        if raw_idx is not None and raw_idx != "":
            cand_idx = _parse_int(raw_idx, -1)
            if cand_idx >= 0 and cand_idx not in used_indices:
                row_index = cand_idx
            else:
                while next_auto_idx in used_indices:
                    next_auto_idx += 1
                row_index = next_auto_idx
        else:
            while next_auto_idx in used_indices:
                next_auto_idx += 1
            row_index = next_auto_idx
        used_indices.add(row_index)

        raw_name = str(entry.get("raw_name") or entry.get("name") or "")
        name = str(entry.get("name") or raw_name)
        en_name = str(entry.get("en_name") or "")
        qty = max(1, _parse_int(entry.get("qty", entry.get("quantity", 1)), 1))
        me = _parse_int(entry.get("me", entry.get("bp_me", 0)), 0)
        te = _parse_int(entry.get("te", entry.get("bp_te", 0)), 0)
        custom_price = _parse_opt_nonneg_float(entry.get("custom_price"))

        raw_tid = _parse_int(entry.get("type_id"), 0)
        is_matched = raw_tid > 0 and entry.get("matched", True) is not False
        opt_tid: int | None = raw_tid if is_matched else None

        if "unit_volume" in entry and entry["unit_volume"] is not None:
            unit_vol = max(0.0, _parse_float(entry["unit_volume"], 0.0))
        elif "_volume" in entry and entry["_volume"] is not None:
            unit_vol = max(0.0, _parse_float(entry["_volume"], 0.0))
        else:
            old_qty = max(1, _parse_int(entry.get("qty", 1), 1))
            unit_vol = max(0.0, _parse_float(entry.get("volume"), 0.0) / old_qty)

        if not is_matched or opt_tid is None:
            unmatched.append(raw_name)
            row, _ = _compute_row_metrics(
                row_index=row_index,
                type_id=None,
                name=name,
                raw_name=raw_name,
                en_name=en_name,
                qty=qty,
                unit_volume=unit_vol,
                portion_size=1,
                sell_price=0.0,
                buy_price=0.0,
                discount=discount,
                custom_price=custom_price,
                me=me,
                te=te,
                selected=False,
                hub=hub,
                skills=skills,
                refine_params=refine_params,
                char_name=char_name,
                is_blueprint=bool(entry.get("is_blueprint")),
                is_bpc=bool(entry.get("is_bpc")),
                runs=max(0, _parse_int(entry.get("runs"), 0)),
                merged_count=max(1, _parse_int(entry.get("merged_count"), 1)),
                source_format=str(entry.get("source_format") or "hangar"),
            )
            rows.append(row)
            continue

        if refresh_prices:
            sell_p, buy_p = price_cache.get(opt_tid, (0.0, 0.0))
        else:
            sell_p = max(0.0, _parse_float(entry.get("sell_price"), 0.0))
            buy_p = max(0.0, _parse_float(entry.get("buy_price"), 0.0))
            if sell_p == 0.0 and buy_p == 0.0:
                sell_p, buy_p = _lookup_prices(opt_tid, hub, region_id)

        portion_size = portion_map.get(opt_tid, max(1, _parse_int(entry.get("portion_size"), 1)))
        selected = bool(entry.get("selected", True))

        row, failed = _compute_row_metrics(
            row_index=row_index,
            type_id=opt_tid,
            name=name,
            raw_name=raw_name,
            en_name=en_name,
            qty=qty,
            unit_volume=unit_vol,
            portion_size=portion_size,
            sell_price=sell_p,
            buy_price=buy_p,
            discount=discount,
            custom_price=custom_price,
            me=me,
            te=te,
            selected=selected,
            hub=hub,
            skills=skills,
            refine_params=refine_params,
            char_name=char_name,
            is_blueprint=bool(entry.get("is_blueprint")),
            is_bpc=bool(entry.get("is_bpc")),
            runs=max(0, _parse_int(entry.get("runs"), 0)),
            merged_count=max(1, _parse_int(entry.get("merged_count"), 1)),
            source_format=str(entry.get("source_format") or "hangar"),
        )
        if failed:
            refine_failed += 1
        rows.append(row)

    return {
        "hub": hub,
        "region": hub,
        "region_id": region_id,
        "discount": discount,
        "char_name": char_name,
        "characters": characters,
        "refine_mode": refine_params["refine_mode"],
        "is_player_facility": refine_params["is_player_facility"],
        "refine_failed": refine_failed,
        "items": rows,
        "unmatched": unmatched,
        "totals": _build_totals(rows),
        "selected_totals": _build_totals(rows, only_selected=True),
    }


def _resolve_entry_cost(entry: dict[str, Any], price_basis: str, discount: float) -> float:
    """确定入库单位成本：显式 `cost_price`/`custom_price` > 指定基准单价（默认买价）。"""
    explicit_cost = _parse_opt_nonneg_float(entry.get("cost_price"))
    if explicit_cost is not None:
        return explicit_cost

    custom_price = _parse_opt_nonneg_float(entry.get("custom_price"))
    if custom_price is not None:
        return custom_price

    if price_basis == "sell":
        if entry.get("sell_unit") is not None:
            return max(0.0, _parse_float(entry.get("sell_unit"), 0.0))
        return max(0.0, _parse_float(entry.get("sell_price"), 0.0) * discount)

    if price_basis == "avg":
        if entry.get("avg_unit") is not None:
            return max(0.0, _parse_float(entry.get("avg_unit"), 0.0))
        sell_p = max(0.0, _parse_float(entry.get("sell_price"), 0.0))
        buy_p = max(0.0, _parse_float(entry.get("buy_price"), 0.0))
        return ((sell_p + buy_p) / 2.0) * discount if (sell_p or buy_p) else 0.0

    # 对齐 QML `EstimateBridge.addToHangar`：默认按买价 × 折扣入库
    if entry.get("buy_unit") is not None:
        return max(0.0, _parse_float(entry.get("buy_unit"), 0.0))
    return max(0.0, _parse_float(entry.get("buy_price"), 0.0) * discount)


@router.post("/add-to-hangar")
def add_estimate_to_hangar(payload: dict[str, Any]) -> dict[str, Any]:
    """将勾选且已匹配的估价行写入指定机库 `inventory_items`（对齐 QML 默认按买价入库）。"""
    inventory_manager.init_db()
    try:
        hangar_id = int(payload["hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id") from exc

    price_basis = str(payload.get("price_basis") or "buy").strip().lower()
    if price_basis not in ("buy", "sell", "avg"):
        price_basis = "buy"
    discount = _resolve_discount(payload)

    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise HTTPException(status_code=400, detail="items 不能为空")

    added = 0
    skipped = 0
    for entry in raw_items:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        if entry.get("selected") is False or entry.get("matched") is False:
            skipped += 1
            continue
        tid = _parse_int(entry.get("type_id"), 0)
        qty = _parse_int(entry.get("qty", entry.get("quantity", 0)), 0)
        if tid <= 0 or qty <= 0:
            skipped += 1
            continue
        cost = _resolve_entry_cost(entry, price_basis, discount)
        item_id = inventory_manager.add_item(hangar_id, tid, qty, cost)
        if item_id > 0:
            added += 1
        else:
            skipped += 1

    if added > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"source": "estimate", "hangar_id": hangar_id, "added": added},
        )
    return {
        "ok": True,
        "hangar_id": hangar_id,
        "price_basis": price_basis,
        "added": added,
        "skipped": skipped,
    }


@router.post("/to-plan")
def estimate_to_plan(payload: dict[str, Any]) -> dict[str, Any]:
    """将选中的估价蓝图/成品行一键创建为工业排产计划，复用 `plan_service.insert_plan`。"""
    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise HTTPException(status_code=400, detail="items 不能为空")

    hub, _region_id = _resolve_hub_and_region(payload)
    char_name = str(payload.get("char_name") or "").strip()
    facility = str(payload.get("facility") or "玩家设施").strip() or "玩家设施"
    mat_hangar_id = payload.get("mat_hangar_id")
    deposit_hangar_id = payload.get("deposit_hangar_id")
    solar_system_id = payload.get("solar_system_id")
    ps = user_settings.get_price_settings()
    db = get_container().db

    created: list[dict[str, Any]] = []
    skipped = 0
    errors: list[str] = []

    for entry in raw_items:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        if entry.get("selected") is False or entry.get("matched") is False:
            skipped += 1
            continue
        tid = _parse_int(entry.get("type_id"), 0)
        if tid <= 0:
            skipped += 1
            continue

        is_bp = bool(entry.get("is_blueprint")) or bool(entry.get("is_bpc"))
        resolved_pid = tid
        if is_bp:
            try:
                bp_prod = db.query_one(
                    "bp",
                    "SELECT product_type_id FROM blueprint_products WHERE blueprint_type_id = ? AND activity = 'manufacturing' LIMIT 1",
                    (tid,),
                )
                if bp_prod and bp_prod[0]:
                    resolved_pid = int(bp_prod[0])
                else:
                    skipped += 1
                    errors.append(f"蓝图 {entry.get('name') or tid} 未找到制造产物")
                    continue
            except Exception as exc:
                skipped += 1
                errors.append(f"解析蓝图产物失败 {tid}: {exc}")
                continue

        runs = max(1, _parse_int(entry.get("runs") or entry.get("qty", 1), 1))
        me = max(0, min(10, _parse_int(entry.get("me", entry.get("bp_me", 0)), 0)))
        te = max(0, min(20, _parse_int(entry.get("te", entry.get("bp_te", 0)), 0)))
        product_name = industry_dialog_queries.get_item_name(db, resolved_pid) or str(entry.get("name") or resolved_pid)

        metrics: dict[str, Any] = {}
        try:
            metrics = plan_service.calculate_plan_metrics(
                {
                    "product_type_id": resolved_pid,
                    "runs": runs,
                    "parallels": 1,
                    "me": me,
                    "te": te,
                    "mat_hub": hub or ps.get("mat_hub") or "Jita",
                    "sell_hub": hub or ps.get("prod_hub") or "Jita",
                    "facility": facility,
                    "char_name": char_name,
                    "solar_system_id": solar_system_id,
                },
                char_name=char_name,
                mat_price_type=str(ps.get("mat_price_type") or "tiered"),
                prod_price_type=str(ps.get("prod_price_type") or "sell"),
                mat_mult=float(ps.get("mat_mult") or 1.0),
                prod_mult=float(ps.get("prod_mult") or 1.0),
            )
        except Exception:
            log.debug("估价转排产预计算失败 product_type_id=%s", resolved_pid, exc_info=True)

        try:
            plan_id = plan_service.insert_plan(
                resolved_pid,
                product_name,
                {"runs": runs, "parallels": 1, "me": me, "te": te, "char": char_name},
                mat_hub=hub,
                sell_hub=hub,
                facility=facility,
                solar_system_id=solar_system_id,
                mat_hangar_id=int(mat_hangar_id) if mat_hangar_id not in (None, "") else None,
                deposit_hangar_id=int(deposit_hangar_id) if deposit_hangar_id not in (None, "") else None,
                metrics=metrics,
            )
            if plan_id > 0:
                created.append(
                    {
                        "plan_id": plan_id,
                        "product_type_id": resolved_pid,
                        "product_name": product_name,
                        "runs": runs,
                    }
                )
            else:
                skipped += 1
                errors.append(f"创建计划失败：{product_name}")
        except Exception as exc:
            skipped += 1
            errors.append(f"创建计划异常 {product_name}: {exc}")

    if created:
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "batch_create", "source": "estimate", "count": len(created)},
        )

    return {
        "ok": True,
        "created": len(created),
        "plans": created,
        "skipped": skipped,
        "errors": errors,
    }
