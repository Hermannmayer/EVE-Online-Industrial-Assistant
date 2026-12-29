"""ESI 个人/军团资产与蓝图树归一化解析器（展开 Office 与集装箱父链并缓存 60s）。"""

from __future__ import annotations

import threading
import time
from typing import Any

from core.logger import log

OFFICE_TYPE_ID = 27
PLAYER_STRUCTURE_ID_MIN = 1_000_000_000_000

_CORP_SAG_FLAGS = frozenset({f"CorpSAG{i}" for i in range(1, 8)})
_KEEP_ROOT_FLAGS_CORP = _CORP_SAG_FLAGS | {"CorpDeliveries", "AssetSafety", "Impounded", "CorpMarket"}
_KEEP_ROOT_FLAGS_PERSONAL = frozenset({"Hangar", "Deliveries", "AssetSafety", "FleetHangar"})
_CONTAINER_INNER_FLAGS = frozenset({"Unlocked", "Locked", "AutoFit", ""})
_SHIP_FITTING_PREFIXES = ("HiSlot", "MedSlot", "LoSlot", "RigSlot", "SubSystemSlot", "ServiceSlot")
_SHIP_FITTING_EXACT = frozenset(
    {
        "DroneBay",
        "FighterBay",
        "FighterTube0",
        "FighterTube1",
        "FighterTube2",
        "FighterTube3",
        "FighterTube4",
        "Cargo",
        "Implant",
        "BoosterBay",
        "Skill",
    }
)

_TREE_CACHE_TTL_S = 60.0
_TREE_CACHE_LOCK = threading.Lock()
_TREE_CACHE: dict[tuple[str, int], tuple[float, dict[str, Any]]] = {}


def invalidate_asset_tree_cache(scope: str | None = None, owner_id: int | None = None) -> None:
    """清理 ESI 资产树归一化缓存；不传参时清空全部。"""
    with _TREE_CACHE_LOCK:
        if scope is None and owner_id is None:
            _TREE_CACHE.clear()
            return
        keys_to_drop = [
            k for k in _TREE_CACHE if (scope is None or k[0] == scope) and (owner_id is None or k[1] == int(owner_id))
        ]
        for k in keys_to_drop:
            _TREE_CACHE.pop(k, None)


def get_cached_tree(scope: str, owner_id: int) -> dict[str, Any] | None:
    """读取未过期的资产树缓存（含 parent_map 与 raw_items）。"""
    if owner_id <= 0:
        return None
    key = (scope, int(owner_id))
    with _TREE_CACHE_LOCK:
        entry = _TREE_CACHE.get(key)
        if entry is None:
            return None
        ts, data = entry
        if time.monotonic() - ts > _TREE_CACHE_TTL_S:
            _TREE_CACHE.pop(key, None)
            return None
        return data


def put_cached_tree(scope: str, owner_id: int, data: dict[str, Any]) -> None:
    """写入资产树短 TTL 缓存。"""
    if owner_id <= 0:
        return
    with _TREE_CACHE_LOCK:
        if len(_TREE_CACHE) >= 32:
            oldest = min(_TREE_CACHE, key=lambda k: _TREE_CACHE[k][0])
            _TREE_CACHE.pop(oldest, None)
        _TREE_CACHE[(scope, int(owner_id))] = (time.monotonic(), data)


def _is_fitted_or_excluded_flag(flag: str) -> bool:
    if flag in _SHIP_FITTING_EXACT:
        return True
    return any(flag.startswith(p) for p in _SHIP_FITTING_PREFIXES)


def build_asset_parent_map(raw_assets: list[dict[str, Any]]) -> dict[int, tuple[int, str, int]]:
    """构建 `item_id -> (location_id, location_flag, type_id)` 映射，供蓝图与箱内物品向上溯源。"""
    parent_map: dict[int, tuple[int, str, int]] = {}
    for raw in raw_assets:
        iid = int(raw.get("item_id") or 0)
        if iid <= 0:
            continue
        lid = int(raw.get("location_id") or 0)
        flag = str(raw.get("location_flag") or "")
        tid = int(raw.get("type_id") or 0)
        parent_map[iid] = (lid, flag, tid)
    return parent_map


def resolve_root_location(
    location_id: int,
    location_flag: str,
    parent_map: dict[int, tuple[int, str, int]],
    *,
    is_corp: bool,
) -> tuple[int, str, bool]:
    """沿 Office 与集装箱父链递归向上解析真实空间站/建筑 ID 与根分部标志。

    返回:
        `(root_location_id, root_location_flag, is_inside_container)`
    """
    cur_lid = int(location_id or 0)
    cur_flag = str(location_flag or "")
    inside_container = False
    visited: set[int] = set()
    keep_flags = _KEEP_ROOT_FLAGS_CORP if is_corp else _KEEP_ROOT_FLAGS_PERSONAL

    for _ in range(12):
        if cur_lid <= 0 or cur_lid in visited:
            break
        node = parent_map.get(cur_lid)
        if node is None:
            break
        visited.add(cur_lid)
        p_lid, p_flag, p_tid = node
        is_office = p_tid == OFFICE_TYPE_ID or p_flag == "OfficeFolder"
        if is_office:
            cur_lid = p_lid
            if cur_flag in ("", "OfficeFolder"):
                cur_flag = "CorpSAG1" if is_corp else "Hangar"
            break
        if _is_fitted_or_excluded_flag(cur_flag):
            return cur_lid, cur_flag, inside_container
        if cur_flag in _CONTAINER_INNER_FLAGS or cur_flag not in keep_flags:
            inside_container = True
            cur_lid = p_lid
            cur_flag = p_flag or cur_flag
            continue
        break

    if is_corp and cur_flag in ("", "OfficeFolder"):
        cur_flag = "CorpDeliveries" if cur_lid >= PLAYER_STRUCTURE_ID_MIN else "CorpSAG1"
    if not is_corp and not cur_flag:
        cur_flag = "Hangar"
    return cur_lid, cur_flag, inside_container


def normalize_assets_with_tree(
    raw_assets: list[dict[str, Any]],
    *,
    is_corp: bool,
    include_containers: bool = True,
) -> tuple[list[dict[str, Any]], dict[int, tuple[int, str, int]], int]:
    """展开军团 Office 与集装箱嵌套树，过滤 Office 本体与船舱装配槽位。

    返回:
        `(归一化条目列表, parent_map, 跳过条目数)`
    """
    parent_map = build_asset_parent_map(raw_assets)
    normalized: list[dict[str, Any]] = []
    skipped = 0
    for raw in raw_assets:
        tid = int(raw.get("type_id") or 0)
        if tid <= 0:
            skipped += 1
            continue
        raw_flag = str(raw.get("location_flag") or "")
        if tid == OFFICE_TYPE_ID or raw_flag == "OfficeFolder":
            skipped += 1
            continue
        if _is_fitted_or_excluded_flag(raw_flag):
            skipped += 1
            continue
        raw_lid = int(raw.get("location_id") or 0)
        root_lid, root_flag, inside_container = resolve_root_location(raw_lid, raw_flag, parent_map, is_corp=is_corp)
        if inside_container and not include_containers:
            skipped += 1
            continue
        if _is_fitted_or_excluded_flag(root_flag):
            skipped += 1
            continue
        entry = dict(raw)
        entry["location_id"] = root_lid
        entry["location_flag"] = root_flag
        entry["_inside_container"] = inside_container
        normalized.append(entry)
    return normalized, parent_map, skipped


def normalize_blueprints_with_tree(
    raw_blueprints: list[dict[str, Any]],
    parent_map: dict[int, tuple[int, str, int]],
    *,
    is_corp: bool,
    include_containers: bool = True,
) -> tuple[list[dict[str, Any]], int]:
    """利用资产树 `parent_map` 将蓝图真实位置解析回空间站/建筑与 `CorpSAG` 分部。"""
    normalized: list[dict[str, Any]] = []
    skipped = 0
    for raw in raw_blueprints:
        tid = int(raw.get("type_id") or 0)
        if tid <= 0:
            skipped += 1
            continue
        raw_lid = int(raw.get("location_id") or 0)
        raw_flag = str(raw.get("location_flag") or "")
        root_lid, root_flag, inside_container = resolve_root_location(raw_lid, raw_flag, parent_map, is_corp=is_corp)
        if inside_container and not include_containers:
            skipped += 1
            continue
        entry = dict(raw)
        entry["location_id"] = root_lid
        entry["location_flag"] = root_flag
        entry["_inside_container"] = inside_container
        normalized.append(entry)
    return normalized, skipped


def format_division_label(loc_flag: str, divisions: dict[str, str], *, is_corp: bool) -> str:
    """将稳定 `location_flag` 转为可读中文分部标签。"""
    flag = str(loc_flag or "").strip()
    if not flag:
        return "主仓库"
    if flag in divisions and divisions[flag]:
        return f"{flag} · {divisions[flag]}" if flag.startswith("CorpSAG") else divisions[flag]
    builtin = {
        "Hangar": "个人机库",
        "Deliveries": "个人交付口",
        "CorpDeliveries": "军团交付口",
        "AssetSafety": "资产安全包裹",
        "Impounded": "欠费扣押",
        "CorpMarket": "军团市场",
        "FleetHangar": "舰队机库",
    }
    if flag in builtin:
        return builtin[flag]
    if is_corp and flag.startswith("CorpSAG"):
        return f"{flag} · 分部 {flag[-1]}"
    return flag


def safe_resolve_structure_names(char_id: int | None, loc_ids: set[int]) -> dict[int, str]:
    """尝试通过 ESI 解析玩家建筑 ID（`>= 1e12`），失败或无权限时优雅降级返回空映射。"""
    struct_ids = {int(lid) for lid in loc_ids if int(lid) >= PLAYER_STRUCTURE_ID_MIN}
    if not struct_ids:
        return {}
    try:
        from services.esi import esi_oauth_resources

        return esi_oauth_resources.resolve_structure_names(char_id, struct_ids)
    except Exception:
        log.debug("解析玩家建筑名称失败，降级显示 ID", exc_info=True)
        return {}
