"""估价剪贴板与物品清单解析器：识别机库、合同、EFT 装配、多买及钱包文本并合并同名条目。"""

from __future__ import annotations

import math
import re
from typing import Any

from core.logger import log
from services.infra.ui_data_service import search_item_by_name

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
_DSCAN_DIST_RE = re.compile(r"^(?:-|\d[\d.,\s]*(?:AU|km|m))$", re.IGNORECASE)
_KILLMAIL_META_RE = re.compile(
    r"^(?:\d{4}\.\d{2}\.\d{2}\s+\d{2}:\d{2}"
    r"|(?:Victim|Corp|Corporation|Alliance|Faction|Destroyed|System|Security|Damage Taken|"
    r"Involved parties|Destroyed items|Dropped items)\s*:?"
    r"|(?:受害者|军团|联盟|派系|摧毁|星系|安全等级|承受伤害|参与人员|被摧毁物品|掉落物品)\s*[:：]?)",
    re.IGNORECASE,
)
_ITEM_STATUS_SUFFIX_RE = re.compile(
    r"\s*(?:\((?:damaged|packaged|cargo|drone\s+bay|fitted)\)|（(?:损坏|包装|货舱|无人机舱)）)\s*$",
    re.IGNORECASE,
)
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


def _parse_int(value: Any, default: int = 0) -> int:
    """将输入值安全解析为整数，失败或非有限数时返回 `default`。"""
    try:
        val = float(str(value).replace(",", "").strip())
        if not math.isfinite(val):
            return default
        return int(val)
    except (TypeError, ValueError, OverflowError):
        return default


def _parse_float(value: Any, default: float = 0.0) -> float:
    """将输入值安全解析为有限浮点数，失败或 NaN/Inf 时返回 `default`。"""
    try:
        val = float(str(value).replace(",", "").strip())
        return val if math.isfinite(val) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _parse_opt_nonneg_float(value: Any) -> float | None:
    """解析可选的非负有限浮点数；空值、非法值、非有限数或负数返回 `None`。"""
    if value is None or value == "":
        return None
    try:
        val = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError, OverflowError):
        return None
    return val if math.isfinite(val) and val >= 0 else None


def _clean_number_token(token: str) -> str:
    """清理数字字符串中的千分位逗号、星号与不间断空格。"""
    return token.rstrip("*").replace(",", "").replace("\u00a0", "").replace(" ", "").strip()


def _is_header_row(parts: list[str]) -> bool:
    """判断拆分后的行文本是否为机库/表格表头行。"""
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
    """剥离蓝图原图/拷贝标记及尾部连接符，保留用于查库的物品名称。"""
    cleaned = _BPC_RE.sub("", name)
    cleaned = _BPO_RE.sub("", cleaned)
    cleaned = _strip_status_suffix(cleaned)
    cleaned = re.sub(r"\s*[-–—]\s*$", "", cleaned)
    cleaned = re.sub(r"\(\s*\)|（\s*）", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.rstrip("*").strip()


def _strip_status_suffix(name: str) -> str:
    """剥离物品名尾部的损坏、包装、货舱、无人机舱等状态标签。"""
    cleaned = name
    while True:
        updated = _ITEM_STATUS_SUFFIX_RE.sub("", cleaned).strip()
        if updated == cleaned:
            break
        cleaned = updated
    return cleaned


def _parse_decimal_qty(token: str) -> int | None:
    """解析整数字段或带 `.0` 的小数数量（如 `1,000.0`），非法返回 None。"""
    cleaned = _clean_number_token(token)
    if not cleaned:
        return None
    if not re.fullmatch(r"\d+(?:\.0+)?", cleaned):
        return None
    return max(1, int(float(cleaned)))


def _parse_single_name_qty(text: str) -> tuple[str, int, str]:
    """从单列文本解析 `(name, qty, raw_unsplit)`，用于识别数量前置/后置及未拆分原名。"""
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


_EFT_OFFLINE_RE = re.compile(r"\s+/OFFLINE\s*$", re.IGNORECASE)
_EFT_EMPTY_ANY_RE = re.compile(r"^\[Empty\s+.+\s+slot\]$", re.IGNORECASE)


def extract_eft_metadata(text: str) -> dict[str, str] | None:
    """从 EFT 配船单首行 `[Ship Name, Fit Name]` 提取舰船名与装配名；非 EFT 返回 None。"""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if _EFT_LOW_EMPTY_RE.match(line) or _EFT_EMPTY_ANY_RE.match(line):
            continue

        m_eft = _EFT_HEADER_RE.match(line)
        if not m_eft:
            return None
        return {
            "ship_name": m_eft.group("ship").strip(),
            "fit_name": (m_eft.group("fit") or "").strip(),
        }
    return None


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
            continue

        if _EFT_LOW_EMPTY_RE.match(line) or _EFT_EMPTY_ANY_RE.match(line):
            in_eft_block = True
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

        if in_eft_block:
            if "\t" in line or _WALLET_DATE_RE.search(line) or _MULTI_SPACE_RE.search(line):
                in_eft_block = False
            else:
                segments = [seg.strip() for seg in line.split(",") if seg.strip()] if "," in line else [line]
                for seg in segments:
                    cleaned_seg = _EFT_OFFLINE_RE.sub("", seg).strip()
                    if not cleaned_seg or _EFT_EMPTY_ANY_RE.match(cleaned_seg):
                        continue
                    name, qty, raw_unsplit = _parse_single_name_qty(cleaned_seg)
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

        if not parts or _is_header_row(parts) or _KILLMAIL_META_RE.match(line):
            continue

        # D-Scan 定向扫描：4 列 type_id \t name \t group \t distance
        if len(parts) == 4 and parts[0].isdigit() and _DSCAN_DIST_RE.match(parts[3]):
            dscan_name = _strip_status_suffix(parts[1].rstrip("*").strip())
            if dscan_name:
                formats_seen.add("dscan")
                entries.append(
                    {
                        "name": dscan_name,
                        "qty": 1,
                        "clip_vol": 0.0,
                        "is_blueprint": False,
                        "is_bpc": False,
                        "me": 0,
                        "te": 0,
                        "runs": 0,
                        "source_format": "dscan",
                    }
                )
            continue

        is_blueprint, is_bpc, me, te, runs = _extract_bp_attrs(line)
        has_contract_hint = (
            is_bpc or bool(_BPO_RE.search(line)) or bool(_ME_RE.search(line)) or bool(_RUNS_RE.search(line))
        )
        has_wallet_hint = bool(_WALLET_DATE_RE.search(line)) and any(kw in line.lower() for kw in ("isk", "星币"))

        if len(parts) == 1:
            single = parts[0].strip()
            name, qty, raw_unsplit = _parse_single_name_qty(single)
            name = _strip_status_suffix(name)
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
            name = _strip_status_suffix(parts[0].rstrip("*").strip())
            qty = 1
            for p in parts[1:]:
                lower = p.lower()
                if any(kw in lower for kw in _VOLUME_KEYWORDS):
                    continue
                if _BPC_RE.search(p) or _BPO_RE.search(p) or _ME_RE.search(p) or _TE_RE.search(p) or _RUNS_RE.search(p):
                    continue
                parsed_qty = _parse_decimal_qty(p)
                if parsed_qty is not None:
                    qty = parsed_qty
                    break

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


def _merge_parsed_entries(
    parsed: list[dict[str, Any]],
    source_format: str,
    db: Any,
) -> tuple[list[dict[str, Any]], list[int], int]:
    """查询解析条目的 `type_id` 并按物品与蓝图属性去重合并，返回 `(merged_list, matched_tids, merged_groups)`。"""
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
    return merged_list, matched_tids, merged_groups
