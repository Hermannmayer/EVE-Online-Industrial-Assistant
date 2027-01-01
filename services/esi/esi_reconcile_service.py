"""本地老角色与 ESI 授权角色身份对齐诊断及一键绑定服务。"""

from __future__ import annotations

from typing import Any

from core.logger import log
from services.esi import char_config_resolver, esi_oauth_tokens
from services.industry import esi_job_dedup
from services.infra.event_bus import EVENT_CHAR_CONFIG_CHANGED, get_event_bus


def inspect_character_alignment() -> dict[str, Any]:
    """扫描 `char_config.json` 与 `esi_tokens`，识别可自动补齐、未关联本地与未关联 ESI 角色。"""
    data = char_config_resolver.load_all_data() or {}
    chars: dict[str, Any] = dict(data.get("characters") or {})
    token_rows = esi_oauth_tokens.list_token_rows()

    esi_by_id: dict[int, str] = {}
    esi_by_lower_name: dict[str, tuple[int, str]] = {}
    for row in token_rows:
        cid = int(row.get("character_id") or 0)
        cname = str(row.get("character_name") or "").strip()
        if cid > 0:
            esi_by_id[cid] = cname
            if cname:
                esi_by_lower_name[cname.lower()] = (cid, cname)

    linked_esi_ids: set[int] = set()
    auto_matchable: list[dict[str, Any]] = []
    unlinked_local: list[dict[str, Any]] = []
    already_linked: list[dict[str, Any]] = []

    for local_name, entry in chars.items():
        if not isinstance(entry, dict):
            continue
        raw_cid = entry.get("esi_character_id")
        try:
            cid = int(raw_cid) if raw_cid not in (None, "", 0) else 0
        except (TypeError, ValueError):
            cid = 0
        if cid > 0 and cid in esi_by_id:
            linked_esi_ids.add(cid)
            already_linked.append(
                {
                    "local_name": local_name,
                    "esi_character_id": cid,
                    "esi_name": str(entry.get("esi_name") or esi_by_id[cid]),
                }
            )
            continue

        exact_hit = esi_by_lower_name.get(local_name.strip().lower())
        if exact_hit is not None:
            hit_id, hit_name = exact_hit
            auto_matchable.append(
                {
                    "local_name": local_name,
                    "esi_character_id": hit_id,
                    "esi_name": hit_name,
                }
            )
        else:
            unlinked_local.append({"local_name": local_name})

    unlinked_esi = [
        {"esi_character_id": cid, "esi_name": cname}
        for cid, cname in sorted(esi_by_id.items())
        if cid not in linked_esi_ids
    ]
    return {
        "ok": True,
        "already_linked": already_linked,
        "auto_matchable": auto_matchable,
        "unlinked_local": unlinked_local,
        "unlinked_esi": unlinked_esi,
    }


def align_characters(
    *,
    mappings: dict[str, int] | None = None,
    auto_match: bool = True,
) -> dict[str, Any]:
    """自动补写同名老角色 ESI 身份，或按 `mappings` 手动绑定自定义昵称并同步归属配置。"""
    data = char_config_resolver.load_all_data() or {}
    chars: dict[str, Any] = dict(data.get("characters") or {})
    token_rows = esi_oauth_tokens.list_token_rows()

    esi_by_id: dict[int, str] = {}
    esi_by_lower_name: dict[str, tuple[int, str]] = {}
    for row in token_rows:
        cid = int(row.get("character_id") or 0)
        cname = str(row.get("character_name") or "").strip()
        if cid > 0:
            esi_by_id[cid] = cname
            if cname:
                esi_by_lower_name[cname.lower()] = (cid, cname)

    updated: list[dict[str, Any]] = []
    installer_binds_delta: dict[str, str] = {}

    if auto_match:
        for local_name, entry in chars.items():
            if not isinstance(entry, dict):
                continue
            raw_cid = entry.get("esi_character_id")
            if raw_cid not in (None, "", 0):
                continue
            hit = esi_by_lower_name.get(local_name.strip().lower())
            if hit is None:
                continue
            hit_id, hit_name = hit
            entry["esi_character_id"] = hit_id
            entry["esi_name"] = hit_name
            chars[local_name] = entry
            installer_binds_delta[str(hit_id)] = local_name
            updated.append({"local_name": local_name, "esi_character_id": hit_id, "esi_name": hit_name, "mode": "auto"})

    if mappings:
        for local_name, raw_cid in mappings.items():
            entry = chars.get(local_name)
            if not isinstance(entry, dict):
                continue
            cid = int(raw_cid or 0)
            if cid <= 0 or cid not in esi_by_id:
                continue
            cname = esi_by_id[cid]
            entry["esi_character_id"] = cid
            entry["esi_name"] = cname
            chars[local_name] = entry
            installer_binds_delta[str(cid)] = local_name
            updated.append({"local_name": local_name, "esi_character_id": cid, "esi_name": cname, "mode": "manual"})

    if updated:
        data["characters"] = chars
        char_config_resolver.save_all_data(data)
        try:
            cur_cfg = esi_job_dedup.get_ownership_config()
            merged_binds = dict(cur_cfg.get("installer_bindings") or {})
            merged_binds.update(installer_binds_delta)
            esi_job_dedup.save_ownership_config(installer_bindings=merged_binds)
        except Exception:
            log.debug("角色对齐后同步 installer_bindings 跳过", exc_info=True)
        get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {"action": "align_characters", "updated": len(updated)})

    return {
        "ok": True,
        "updated_count": len(updated),
        "updated": updated,
        "alignment": inspect_character_alignment(),
    }


def get_esi_local_health_report() -> dict[str, Any]:
    """只读扫描本地数据与 ESI 实盘之间的 5 项衔接健康状态，供向导弹窗展示。"""
    from core.container import get_container
    from services.storage import esi_blueprint_reconcile, hangar_service

    alignment = inspect_character_alignment()
    esi_configured = bool(esi_oauth_tokens.list_token_rows())

    hangars = hangar_service.get_hangars()
    bindings = hangar_service.get_all_hangar_esi_bindings()
    esi_bound_count = sum(1 for b in bindings.values() if str(b.get("mode") or "manual").lower() != "manual")

    manual_with_stock: list[dict[str, Any]] = []
    local_cost_item_count = 0
    opening_lots_count = 0
    local_plan_lots_count = 0
    unbound_active_plans = 0
    pending_started_count = 0

    try:
        with get_container().db.connect("user") as conn:
            has_inv = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory_items'"
            ).fetchone()
            if has_inv:
                inv_stats: dict[int, tuple[int, int]] = {}
                for hid, cnt, cost_cnt in conn.execute(
                    "SELECT hangar_id, COUNT(*), SUM(CASE WHEN cost_price > 0 THEN 1 ELSE 0 END) "
                    "FROM inventory_items WHERE quantity > 0 GROUP BY hangar_id"
                ).fetchall():
                    inv_stats[int(hid)] = (int(cnt or 0), int(cost_cnt or 0))
                for h in hangars:
                    hid = int(h["id"])
                    mode = str((bindings.get(str(hid)) or {}).get("mode") or "manual").lower()
                    if mode == "manual" and hid in inv_stats:
                        cnt, cost_cnt = inv_stats[hid]
                        if cnt > 0:
                            manual_with_stock.append(
                                {
                                    "hangar_id": hid,
                                    "name": str(h.get("name") or f"#{hid}"),
                                    "item_count": cnt,
                                    "cost_item_count": cost_cnt,
                                }
                            )
                row_cost = conn.execute(
                    "SELECT COUNT(DISTINCT type_id) FROM inventory_items WHERE quantity > 0 AND cost_price > 0"
                ).fetchone()
                local_cost_item_count = int(row_cost[0] or 0) if row_cost else 0

            has_lots = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cost_lot_entries'"
            ).fetchone()
            if has_lots:
                for sk, cnt in conn.execute(
                    "SELECT source_kind, COUNT(*) FROM cost_lot_entries "
                    "WHERE source_kind IN ('local_inventory_opening', 'local_plan_output') GROUP BY source_kind"
                ).fetchall():
                    if sk == "local_inventory_opening":
                        opening_lots_count = int(cnt or 0)
                    elif sk == "local_plan_output":
                        local_plan_lots_count = int(cnt or 0)

            has_plans = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='production_plans'"
            ).fetchone()
            has_jobs = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='esi_industry_jobs'"
            ).fetchone()
            has_binds = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='plan_esi_job_bindings'"
            ).fetchone()
            if has_plans:
                bound_plan_ids: set[int] = set()
                bound_job_ids: set[int] = set()
                if has_binds:
                    for pid, jid in conn.execute("SELECT plan_id, job_id FROM plan_esi_job_bindings").fetchall():
                        if pid:
                            bound_plan_ids.add(int(pid))
                        if jid:
                            bound_job_ids.add(int(jid))
                active_rows = conn.execute(
                    "SELECT id FROM production_plans WHERE LOWER(status) IN ('in_progress', 'running', 'ready')"
                ).fetchall()
                unbound_active_plans = sum(1 for r in active_rows if int(r[0]) not in bound_plan_ids)
                if has_jobs:
                    active_job_tids = {
                        int(r[1])
                        for r in conn.execute(
                            "SELECT job_id, product_type_id FROM esi_industry_jobs "
                            "WHERE LOWER(status) IN ('active', 'ready') AND product_type_id > 0"
                        ).fetchall()
                        if int(r[0]) not in bound_job_ids
                    }
                    if active_job_tids:
                        pending_rows = conn.execute(
                            "SELECT product_type_id FROM production_plans WHERE LOWER(status) = 'pending'"
                        ).fetchall()
                        pending_started_count = sum(1 for r in pending_rows if int(r[0] or 0) in active_job_tids)
    except Exception:
        log.debug("扫描衔接健康状态时部分表查询失败，返回已统计项", exc_info=True)

    dup_preview: dict[str, Any] = {"pairs": []}
    try:
        dup_preview = esi_blueprint_reconcile.preview_and_merge_duplicate_blueprints(dry_run=True)
    except Exception:
        log.debug("扫描重复蓝图跳过", exc_info=True)
    dup_pairs = list(dup_preview.get("pairs") or [])

    auto_cnt = len(alignment["auto_matchable"])
    unlinked_local_cnt = len(alignment["unlinked_local"])
    unlinked_esi_cnt = len(alignment["unlinked_esi"])
    dup_cnt = len(dup_pairs)
    cost_gap = 1 if (local_cost_item_count > 0 and opening_lots_count == 0) else 0
    issue_count = auto_cnt + unlinked_local_cnt + dup_cnt + pending_started_count + cost_gap

    return {
        "ok": True,
        "esi_configured": esi_configured,
        "issue_count": issue_count,
        "characters": {
            **alignment,
            "auto_matchable_count": auto_cnt,
            "unlinked_local_count": unlinked_local_cnt,
            "unlinked_esi_count": unlinked_esi_cnt,
        },
        "manual_hangars": {
            "esi_bound_count": esi_bound_count,
            "manual_with_stock_count": len(manual_with_stock),
            "items": manual_with_stock,
        },
        "duplicate_blueprints": {
            "duplicate_count": dup_cnt,
            "pairs": dup_pairs[:20],
        },
        "industry_plans": {
            "unbound_active_plans": unbound_active_plans,
            "pending_started_count": pending_started_count,
        },
        "ledger_costs": {
            "local_cost_item_count": local_cost_item_count,
            "opening_lots_count": opening_lots_count,
            "local_plan_lots_count": local_plan_lots_count,
        },
    }
