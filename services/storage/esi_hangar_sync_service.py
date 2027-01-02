"""已绑定 ESI 机库（资产与蓝图）后台同步服务（尊重 1h 缓存 TTL 与优先级强刷）。"""

from __future__ import annotations

import json
import time
from collections import OrderedDict
from datetime import UTC, datetime
from typing import Any

from core.container import get_container
from core.logger import log
from core.sql_utils import chunked, in_placeholders
from services.esi import esi_oauth_service
from services.esi.asset_tree_resolver import (
    PLAYER_STRUCTURE_ID_MIN,
    format_division_label,
    get_cached_tree,
    invalidate_asset_tree_cache,
    normalize_assets_with_tree,
    normalize_blueprints_with_tree,
    put_cached_tree,
    safe_resolve_structure_names,
)
from services.infra import name_resolver
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, get_event_bus
from services.market.financial_cost_bridge import lookup_ledger_unit_costs
from services.storage import esi_blueprint_reconcile, hangar_service

DEFAULT_HANGAR_CACHE_TTL_SECONDS = 3600
_CORP_NAME_CACHE: OrderedDict[int, tuple[float, str]] = OrderedDict()
_CORP_NAME_TTL_S = 86400.0
_CORP_NAME_MAX_SIZE = 512


def invalidate_corp_name_cache(*_args: Any, **_kwargs: Any) -> None:
    """清空军团名称缓存。"""
    _CORP_NAME_CACHE.clear()


from core.cache_generation import register_cache_invalidator as _register_cache_invalidator  # noqa: E402

_register_cache_invalidator(invalidate_corp_name_cache)


def _resolve_corp_name(corp_id: int) -> str:
    """通过公开 ESI 获取军团名称（带 24h 有界 LRU 缓存，失败优雅降级为空串）。"""
    cid = int(corp_id or 0)
    if cid <= 0:
        return ""
    now = time.monotonic()
    cached = _CORP_NAME_CACHE.get(cid)
    if cached and (now - cached[0]) < _CORP_NAME_TTL_S:
        _CORP_NAME_CACHE.move_to_end(cid)
        return cached[1]
    try:
        import urllib.request

        from core.outbound_http import OutboundPolicy, open_url
        from services.esi import esi_oauth_scopes

        req = urllib.request.Request(
            f"{esi_oauth_scopes.ESI_BASE.rstrip('/')}/corporations/{cid}/",
            headers={"User-Agent": "EVE-Industrial-Assistant"},
        )
        with open_url(req, policy=OutboundPolicy.TRUSTED_API, timeout=3.0, max_retries=0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        name = str((payload or {}).get("name") or "").strip()
        if name:
            _CORP_NAME_CACHE[cid] = (now, name)
            _CORP_NAME_CACHE.move_to_end(cid)
            while len(_CORP_NAME_CACHE) > _CORP_NAME_MAX_SIZE:
                _CORP_NAME_CACHE.popitem(last=False)
        return name
    except Exception:
        log.debug("解析军团名称失败 corp_id=%s", cid, exc_info=True)
        return ""


def _resolve_station_meta(loc_ids: set[int]) -> dict[int, tuple[str, int, str]]:
    """批量解析 NPC 空间站为 `{station_id: (station_name, solar_system_id, solar_system_en_name)}`。"""
    npc_ids = sorted(int(lid) for lid in loc_ids if 0 < int(lid) < PLAYER_STRUCTURE_ID_MIN)
    if not npc_ids:
        return {}
    out: dict[int, tuple[str, int, str]] = {}
    try:
        with get_container().db.connect("ref") as conn:
            for batch in chunked(npc_ids, 400):
                marks = in_placeholders(len(batch))
                rows = conn.execute(
                    f"SELECT s.station_id, s.station_name, COALESCE(s.solar_system_id, 0), COALESCE(ss.solar_system_name, '') "
                    f"FROM station s LEFT JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id "
                    f"WHERE s.station_id IN ({marks})",
                    tuple(batch),
                ).fetchall()
                for sid, sname, sys_id, sys_name in rows:
                    out[int(sid)] = (str(sname or f"位置 {sid}"), int(sys_id or 0), str(sys_name or ""))
    except Exception:
        log.debug("ESI 预览批量解析 NPC 空间站与星系失败", exc_info=True)
    return out


def _resolve_systems_by_prefix(names: set[str]) -> dict[str, tuple[int, str]]:
    """根据建筑名前缀（如 `New Caldari - ...`）批量匹配 `solar_system` 表。"""
    clean = sorted({n.strip() for n in names if n and n.strip()})
    if not clean:
        return {}
    out: dict[str, tuple[int, str]] = {}
    try:
        with get_container().db.connect("ref") as conn:
            for batch in chunked(clean, 200):
                lower_vals = [n.lower() for n in batch]
                marks = in_placeholders(len(lower_vals))
                rows = conn.execute(
                    f"SELECT solar_system_id, solar_system_name FROM solar_system "
                    f"WHERE LOWER(solar_system_name) IN ({marks})",
                    tuple(lower_vals),
                ).fetchall()
                for sys_id, sys_name in rows:
                    key = str(sys_name or "").strip().lower()
                    if key:
                        out[key] = (int(sys_id), str(sys_name or ""))
    except Exception:
        log.debug("按玩家建筑前缀解析星系失败", exc_info=True)
    return out


def _resolve_type_names(type_ids: set[int]) -> dict[int, str]:
    clean_ids = sorted(tid for tid in type_ids if tid > 0)
    if not clean_ids:
        return {}
    try:
        conn = get_container().db.direct_connect("ref")
        try:
            return name_resolver.resolve_item_names_batch(conn, clean_ids)
        finally:
            conn.close()
    except Exception:
        log.debug("ESI 机库同步补齐物品名称失败", exc_info=True)
        return {}


def _resolve_station_names(loc_ids: set[int]) -> dict[int, str]:
    npc_ids = {int(lid) for lid in loc_ids if 0 < int(lid) < 1_000_000_000_000}
    if not npc_ids:
        return {}
    try:
        raw = name_resolver.resolve_stations_by_ids(npc_ids)
        return {int(k): str(v[0] or f"位置 {k}") for k, v in raw.items()}
    except Exception:
        log.debug("ESI 机库同步补齐空间站名称失败", exc_info=True)
        return {}


def fetch_and_group_esi_inventory(
    *,
    scope: str,
    kind: str,
    char_id: int | None,
    include_containers: bool = True,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """拉取个人或军团 ESI 资产/蓝图并按空间站/建筑与 CorpSAG 分部聚合。"""
    is_corp = scope == "corp"
    if force_refresh and not is_corp and int(char_id or 0) > 0:
        invalidate_asset_tree_cache(scope, int(char_id or 0))

    if kind == "blueprints":
        res = (
            esi_oauth_service.fetch_corp_blueprints(char_id)
            if is_corp
            else esi_oauth_service.fetch_personal_blueprints(char_id)
        )
    else:
        res = (
            esi_oauth_service.fetch_corp_assets(char_id)
            if is_corp
            else esi_oauth_service.fetch_personal_assets(char_id)
        )

    if not res.get("ok"):
        return {
            "ok": False,
            "scope": scope,
            "kind": kind,
            "char_id": res.get("character_id") or char_id,
            "corp_id": res.get("corporation_id"),
            "groups": [],
            "error": str(res.get("error") or "拉取 ESI 数据失败"),
            "error_code": res.get("error_code"),
        }

    eff_owner = (
        int(res.get("corporation_id") or res.get("character_id") or char_id or 0)
        if is_corp
        else int(res.get("character_id") or char_id or 0)
    )
    if force_refresh and eff_owner > 0:
        invalidate_asset_tree_cache(scope, eff_owner)
    raw_items: list[dict[str, Any]] = list(res.get("items") or [])
    divisions: dict[str, str] = dict(res.get("divisions") or {})
    warnings: list[str] = list(res.get("warnings") or [])
    if res.get("divisions_warning"):
        warnings.append(str(res["divisions_warning"]))

    if kind == "blueprints":
        cached_tree = None if force_refresh else get_cached_tree(scope, eff_owner)
        parent_map: dict[int, tuple[int, str, int]] = {}
        if cached_tree and isinstance(cached_tree.get("parent_map"), dict):
            parent_map = cached_tree["parent_map"]
            if not divisions and isinstance(cached_tree.get("divisions"), dict):
                divisions = dict(cached_tree["divisions"])
        else:
            assets_res = (
                esi_oauth_service.fetch_corp_assets(char_id)
                if is_corp
                else esi_oauth_service.fetch_personal_assets(char_id)
            )
            if assets_res.get("ok"):
                _, parent_map, _ = normalize_assets_with_tree(
                    list(assets_res.get("items") or []),
                    is_corp=is_corp,
                    include_containers=include_containers,
                )
                if not divisions and isinstance(assets_res.get("divisions"), dict):
                    divisions = dict(assets_res["divisions"])
                put_cached_tree(scope, eff_owner, {"parent_map": parent_map, "divisions": divisions})
            elif is_corp:
                warnings.append("未能拉取军团资产树，部分 Office/集装箱内蓝图可能仍显示为容器 ID")
        raw_items, _skipped_bp = normalize_blueprints_with_tree(
            raw_items, parent_map, is_corp=is_corp, include_containers=include_containers
        )
    else:
        raw_items, parent_map, _skipped_asset = normalize_assets_with_tree(
            raw_items, is_corp=is_corp, include_containers=include_containers
        )
        put_cached_tree(scope, eff_owner, {"parent_map": parent_map, "divisions": divisions})

    type_ids = {int(it.get("type_id") or 0) for it in raw_items if int(it.get("type_id") or 0) > 0}
    loc_ids = {int(it.get("location_id") or 0) for it in raw_items if int(it.get("location_id") or 0) > 0}
    type_names = _resolve_type_names(type_ids)
    station_meta = _resolve_station_meta(loc_ids)
    struct_names = safe_resolve_structure_names(char_id or res.get("character_id"), loc_ids)

    prefixes = {
        sname.split(" - ", 1)[0].strip() for sname in struct_names.values() if isinstance(sname, str) and " - " in sname
    }
    prefix_sys_map = _resolve_systems_by_prefix(prefixes)

    loc_info: dict[int, tuple[str, int, str, str]] = {}
    all_sys_ids: set[int] = set()
    for lid in loc_ids:
        if lid in station_meta:
            sname, sys_id, sys_name = station_meta[lid]
            loc_info[lid] = (sname, sys_id, sys_name, "station")
            if sys_id > 0:
                all_sys_ids.add(sys_id)
        elif lid in struct_names:
            sname = str(struct_names[lid] or f"建筑 #{lid}")
            pref = sname.split(" - ", 1)[0].strip().lower() if " - " in sname else ""
            sys_id, sys_name = prefix_sys_map.get(pref, (0, ""))
            loc_info[lid] = (sname, sys_id, sys_name, "structure")
            if sys_id > 0:
                all_sys_ids.add(sys_id)
        else:
            kind_lbl = "structure" if lid >= PLAYER_STRUCTURE_ID_MIN else "other"
            loc_info[lid] = (f"建筑/容器 #{lid}" if lid > 0 else "未知位置", 0, "", kind_lbl)

    sys_display_map: dict[int, str] = {}
    if all_sys_ids:
        try:
            sys_display_map = name_resolver.resolve_system_display_names_batch(sorted(all_sys_ids))
        except Exception:
            log.debug("解析星系双语名称跳过", exc_info=True)

    grouped: dict[str, dict[str, Any]] = {}
    for raw in raw_items:
        tid = int(raw.get("type_id") or 0)
        lid = int(raw.get("location_id") or 0)
        if tid <= 0:
            continue
        loc_flag = str(raw.get("location_flag") or ("CorpSAG1" if is_corp else "Hangar"))
        div_label = format_division_label(loc_flag, divisions, is_corp=is_corp)
        key = f"{lid}:{loc_flag}"
        loc_name, sys_id, raw_sys_name, loc_kind = loc_info.get(
            lid, (f"建筑/容器 #{lid}" if lid > 0 else "未知位置", 0, "", "other")
        )
        sys_display = sys_display_map.get(sys_id) or raw_sys_name or "未知星系"
        bucket = grouped.get(key)
        if bucket is None:
            label = f"{loc_name} · {div_label}" if is_corp else loc_name
            bucket = {
                "key": key,
                "label": label,
                "solar_system_id": sys_id,
                "solar_system_name": sys_display,
                "location_id": lid,
                "location_name": loc_name,
                "location_kind": loc_kind,
                "division": div_label,
                "location_flag": loc_flag,
                "count": 0,
                "items": [],
            }
            grouped[key] = bucket

        t_name = type_names.get(tid) or str(tid)
        if kind == "blueprints":
            rq = raw.get("quantity")
            rr = raw.get("runs")
            raw_qty = int(rq) if rq is not None else 1
            raw_runs = int(rr) if rr is not None else -1
            is_bpo = raw_qty == -1 or raw_runs == -1
            item_entry: dict[str, Any] = {
                "item_id": int(raw.get("item_id") or 0),
                "type_id": tid,
                "blueprint_type_id": tid,
                "name": t_name,
                "is_bpo": is_bpo,
                "me_level": int(raw.get("material_efficiency") or 0),
                "te_level": int(raw.get("time_efficiency") or 0),
                "runs": 0 if is_bpo else max(1, raw_runs),
                "quantity": 1 if raw_qty < 0 else max(1, raw_qty),
                "location_flag": loc_flag,
            }
        else:
            item_entry = {
                "item_id": int(raw.get("item_id") or 0),
                "type_id": tid,
                "name": t_name,
                "quantity": max(0, int(raw.get("quantity") or 0)),
                "is_singleton": bool(raw.get("is_singleton")),
                "location_flag": loc_flag,
            }
        bucket["items"].append(item_entry)
        bucket["count"] += 1

    for bucket in grouped.values():
        agg_qty: dict[int, tuple[str, int]] = {}
        for it in bucket["items"]:
            it_tid = int(it.get("type_id") or 0)
            if it_tid <= 0:
                continue
            prev = agg_qty.get(it_tid)
            q_add = max(1, int(it.get("quantity") or 1))
            if prev is None:
                agg_qty[it_tid] = (str(it.get("name") or it_tid), q_add)
            else:
                agg_qty[it_tid] = (prev[0], prev[1] + q_add)
        top_sorted = sorted(agg_qty.items(), key=lambda kv: (-kv[1][1], kv[1][0]))[:5]
        bucket["top_items"] = [{"type_id": k, "name": v[0], "quantity": v[1]} for k, v in top_sorted]

    groups = sorted(
        grouped.values(),
        key=lambda g: (
            str(g.get("solar_system_name") or ""),
            str(g.get("location_name") or ""),
            str(g.get("location_flag") or ""),
        ),
    )
    corp_id_val = res.get("corporation_id")
    corp_name = _resolve_corp_name(int(corp_id_val or 0)) if (is_corp and corp_id_val) else ""
    return {
        "ok": True,
        "scope": scope,
        "kind": kind,
        "char_id": res.get("character_id"),
        "corp_id": corp_id_val,
        "corp_name": corp_name,
        "groups": groups,
        "warnings": warnings,
        "divisions_warning": res.get("divisions_warning"),
    }


def _record_esi_ledger_safe(
    conn: Any,
    hangar_id: int,
    type_id: int,
    qty_delta: int,
    unit_cost: float,
    mode: str,
) -> None:
    if qty_delta == 0:
        return
    try:
        from domain.inventory_ledger import LedgerEventType
        from services.storage.inventory_ops import _record_ledger

        _record_ledger(
            conn,
            hangar_id,
            type_id,
            LedgerEventType.STOCK_ADJUST,
            int(qty_delta),
            float(unit_cost or 0.0),
            source="esi_sync",
            note=f"mode={mode}",
        )
    except Exception:
        log.debug("ESI 机库同步写入 inventory_ledger 跳过 hid=%s tid=%s", hangar_id, type_id, exc_info=True)


def apply_items_preserve_cost(hangar_id: int, aggregated_qty: dict[int, int], mode: str) -> int:
    """将聚合后的物品数量写入机库；保留原 ``cost_price``，0 成本自动回填账本均价并记录库存账本。"""
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    applied = 0
    with get_container().db.connect("user") as conn:
        existing_rows = conn.execute(
            "SELECT id, type_id, quantity, COALESCE(cost_price, 0) FROM inventory_items WHERE hangar_id = ? ORDER BY id",
            (hangar_id,),
        ).fetchall()
        by_type: dict[int, list[tuple[int, int, float]]] = {}
        for row_id, tid_raw, qty_raw, cost_raw in existing_rows:
            tid_int = int(tid_raw or 0)
            by_type.setdefault(tid_int, []).append((int(row_id), int(qty_raw or 0), float(cost_raw or 0.0)))

        canonical: dict[int, tuple[int, int, float]] = {}
        for tid_int, entries in by_type.items():
            keep_id = entries[0][0]
            keep_cost = entries[0][2]
            total_qty = sum(q for _, q, _ in entries)
            canonical[tid_int] = (keep_id, total_qty, keep_cost)
            if len(entries) > 1:
                dup_ids = [eid for eid, _, _ in entries[1:]]
                placeholders = ",".join("?" for _ in dup_ids)
                conn.execute(f"DELETE FROM inventory_items WHERE id IN ({placeholders})", tuple(dup_ids))
                conn.execute(
                    "UPDATE inventory_items SET quantity = ?, created_at = ? WHERE id = ?",
                    (total_qty, now, keep_id),
                )

        need_cost_tids = {
            int(tid)
            for tid, qty in aggregated_qty.items()
            if tid > 0 and qty > 0 and (tid not in canonical or canonical[tid][2] <= 0)
        }
        ledger_costs = lookup_ledger_unit_costs(need_cost_tids) if need_cost_tids else {}

        seen_tids: set[int] = set()
        for tid, qty in aggregated_qty.items():
            if tid <= 0 or qty <= 0:
                continue
            seen_tids.add(tid)
            existing = canonical.get(tid)
            if existing is not None:
                item_id, old_qty, old_cost = existing
                new_qty = qty if mode == "full" else (old_qty + qty)
                eff_cost = old_cost if old_cost > 0 else float(ledger_costs.get(tid, 0.0))
                if old_cost <= 0 and eff_cost > 0:
                    conn.execute(
                        "UPDATE inventory_items SET quantity = ?, cost_price = ?, created_at = ? WHERE id = ?",
                        (new_qty, eff_cost, now, item_id),
                    )
                else:
                    conn.execute(
                        "UPDATE inventory_items SET quantity = ?, created_at = ? WHERE id = ?",
                        (new_qty, now, item_id),
                    )
                _record_esi_ledger_safe(conn, hangar_id, tid, new_qty - old_qty, eff_cost, mode)
            else:
                eff_cost = float(ledger_costs.get(tid, 0.0))
                conn.execute(
                    "INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (hangar_id, tid, qty, eff_cost, now),
                )
                _record_esi_ledger_safe(conn, hangar_id, tid, qty, eff_cost, mode)
            applied += 1

        if mode == "full":
            stale_entries = [
                (item_id, tid_int, old_qty, old_cost)
                for tid_int, (item_id, old_qty, old_cost) in canonical.items()
                if tid_int not in seen_tids
            ]
            stale_ids = [e[0] for e in stale_entries]
            for start in range(0, len(stale_ids), 500):
                batch = stale_ids[start : start + 500]
                placeholders = ",".join("?" for _ in batch)
                conn.execute(f"DELETE FROM inventory_items WHERE id IN ({placeholders})", tuple(batch))
                applied += len(batch)
            for _item_id, tid_int, old_qty, old_cost in stale_entries:
                if old_qty > 0:
                    _record_esi_ledger_safe(conn, hangar_id, tid_int, -old_qty, old_cost, mode)
    return applied


def apply_groups_to_hangar(
    *,
    hangar_id: int,
    scope: str,
    kind: str,
    mode: str,
    chosen_groups: list[dict[str, Any]],
) -> dict[str, Any]:
    """将分组后的 ESI 资产或蓝图写入指定机库并发布库存变更事件。"""
    if not chosen_groups:
        return {"ok": True, "applied": 0, "skipped": 0, "message": "未选中任何可同步的分组"}

    if kind == "blueprints":
        applied, skipped = esi_blueprint_reconcile.apply_blueprints_smart_reconcile(
            hangar_id=hangar_id,
            scope=scope,
            mode=mode,
            chosen_groups=chosen_groups,
        )
        if applied > 0:
            get_event_bus().publish(
                EVENT_INVENTORY_CHANGED,
                {"action": "esi_import_blueprints", "scope": scope, "hangar_id": hangar_id, "applied": applied},
            )
        return {
            "ok": True,
            "applied": applied,
            "skipped": skipped,
            "message": f"已同步 {applied} 张蓝图到机库 #{hangar_id}" + (f"（跳过 {skipped}）" if skipped else ""),
        }

    aggregated_qty: dict[int, int] = {}
    skipped = 0
    for grp in chosen_groups:
        for it in grp.get("items") or []:
            tid = int(it.get("type_id") or 0)
            qty = int(it.get("quantity") or 0)
            if tid <= 0 or qty <= 0:
                skipped += 1
                continue
            aggregated_qty[tid] = aggregated_qty.get(tid, 0) + qty

    applied = apply_items_preserve_cost(hangar_id, aggregated_qty, mode)
    if applied > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "esi_import_items", "scope": scope, "hangar_id": hangar_id, "applied": applied},
        )
    return {
        "ok": True,
        "applied": applied,
        "skipped": skipped,
        "message": f"已同步 {len(aggregated_qty)} 种物品（变更 {applied} 项，已保留原有成本价）到机库 #{hangar_id}",
    }


def _is_binding_fresh(binding: dict[str, Any], ttl_seconds: int) -> bool:
    if ttl_seconds <= 0:
        return False
    raw = str(binding.get("last_synced_at") or "").strip()
    if not raw:
        return False
    try:
        synced_at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if synced_at.tzinfo is None:
            synced_at = synced_at.replace(tzinfo=UTC)
        age = (datetime.now(UTC) - synced_at).total_seconds()
        return 0 <= age < ttl_seconds
    except (ValueError, TypeError):
        return False


def sync_single_bound_hangar(
    hangar_id: int,
    *,
    kind: str = "both",
    mode: str = "full",
    force: bool = False,
    cache_ttl_seconds: int = DEFAULT_HANGAR_CACHE_TTL_SECONDS,
    refresh_snapshot: bool = True,
) -> dict[str, Any]:
    """按机库 `esi_binding` 同步资产/蓝图；非 `force` 且在缓存 TTL 内时跳过。"""
    binding = hangar_service.get_hangar_esi_binding(hangar_id)
    bind_mode = str(binding.get("mode") or "manual").strip().lower()
    if bind_mode == "manual":
        return {
            "ok": False,
            "applied": 0,
            "skipped": 0,
            "error_code": "manual_mode",
            "message": "该机库当前为手动模式，未绑定 ESI 仓库/分部，已拒绝覆盖同步。",
        }

    if not force and _is_binding_fresh(binding, cache_ttl_seconds):
        return {
            "ok": True,
            "applied": 0,
            "skipped": 1,
            "reason": "cache_fresh",
            "binding": binding,
            "message": "机库仍在 ESI 缓存有效期内，已跳过",
        }

    char_id = int(binding["char_id"]) if binding.get("char_id") else None
    target_loc = int(binding["location_id"]) if binding.get("location_id") else None
    target_flag = str(binding.get("location_flag") or binding.get("division") or "").strip()
    target_corp = int(binding["corporation_id"]) if binding.get("corporation_id") else None
    include_containers = bool(binding.get("include_containers", True))

    candidate_cids: list[int | None] = [char_id]
    if bind_mode == "corp" and target_corp:
        for trow in esi_oauth_service.list_token_rows():
            tcid = int(trow.get("character_id") or 0)
            if tcid > 0 and tcid != char_id:
                candidate_cids.append(tcid)

    kinds = ["items", "blueprints"] if kind == "both" else [kind]
    total_applied = 0
    total_skipped = 0
    messages: list[str] = []
    last_error: dict[str, Any] | None = None

    for k in kinds:
        preview: dict[str, Any] | None = None
        for cid_try in candidate_cids:
            attempt = fetch_and_group_esi_inventory(
                scope=bind_mode,
                kind=k,
                char_id=cid_try,
                include_containers=include_containers,
                force_refresh=force,
            )
            if attempt.get("ok"):
                if (
                    bind_mode == "corp"
                    and target_corp
                    and attempt.get("corp_id")
                    and int(attempt["corp_id"]) != target_corp
                ):
                    continue
                preview = attempt
                break
            last_error = attempt
        if preview is None:
            err_src = last_error or {}
            return {
                "ok": False,
                "applied": total_applied,
                "skipped": total_skipped,
                "message": str(err_src.get("error") or "ESI 拉取失败，未写入本地机库"),
                "error_code": err_src.get("error_code"),
            }

        matched_groups: list[dict[str, Any]] = []
        for grp in preview.get("groups") or []:
            if target_loc and int(grp.get("location_id") or 0) != target_loc:
                continue
            if bind_mode == "corp" and target_flag:
                loc_flag = str(grp.get("location_flag") or "")
                div_label = str(grp.get("division") or "")
                if target_flag not in (loc_flag, div_label):
                    continue
            matched_groups.append(grp)

        if not matched_groups:
            messages.append(f"{k}: 未匹配到绑定位置/分部")
            continue

        res = apply_groups_to_hangar(
            hangar_id=hangar_id,
            scope=bind_mode,
            kind=k,
            mode=mode,
            chosen_groups=matched_groups,
        )
        total_applied += int(res.get("applied") or 0)
        total_skipped += int(res.get("skipped") or 0)
        messages.append(str(res.get("message") or ""))

    if refresh_snapshot and total_applied > 0:
        try:
            from services.storage import asset_snapshot_service

            asset_snapshot_service.record_snapshot()
        except Exception:
            log.debug("ESI 机库同步后刷新总净资产快照跳过", exc_info=True)
    try:
        updated_binding = {**binding, "last_synced_at": datetime.now(UTC).isoformat()}
        hangar_service.save_hangar_esi_binding(hangar_id, updated_binding)
        binding = updated_binding
    except Exception:
        log.debug("更新机库 last_synced_at 跳过", exc_info=True)
    return {
        "ok": True,
        "applied": total_applied,
        "skipped": total_skipped,
        "binding": binding,
        "message": "；".join(m for m in messages if m) or "同步完成",
    }


def sync_all_bound_hangars(
    *,
    force: bool = False,
    priority_hangar_ids: set[int] | None = None,
    cache_ttl_seconds: int = DEFAULT_HANGAR_CACHE_TTL_SECONDS,
) -> dict[str, Any]:
    """遍历全部已绑定 ESI 机库执行同步；`priority_hangar_ids` 强制忽略缓存刷新。"""
    bindings = hangar_service.get_all_hangar_esi_bindings()
    priority = {int(h) for h in (priority_hangar_ids or set()) if int(h or 0) > 0}
    synced = 0
    skipped = 0
    errors: list[str] = []
    details: dict[str, Any] = {}

    for hid_str, b in bindings.items():
        if str(b.get("mode") or "manual").strip().lower() == "manual":
            continue
        try:
            hid = int(hid_str)
        except (TypeError, ValueError):
            continue
        should_force = bool(force or (hid in priority))
        try:
            res = sync_single_bound_hangar(
                hid,
                kind="both",
                mode="full",
                force=should_force,
                cache_ttl_seconds=cache_ttl_seconds,
                refresh_snapshot=False,
            )
            details[hid_str] = res
            if res.get("ok"):
                if res.get("reason") == "cache_fresh":
                    skipped += 1
                else:
                    synced += 1
            else:
                errors.append(f"机库 #{hid}: {res.get('message') or '同步失败'}")
        except Exception as exc:
            log.warning("后台同步绑定机库失败 hid=%s: %s", hid, exc, exc_info=True)
            errors.append(f"机库 #{hid}: {exc}")

    return {
        "ok": len(errors) == 0,
        "synced": synced,
        "skipped": skipped,
        "errors": errors,
        "details": details,
    }
