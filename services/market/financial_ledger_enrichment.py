"""财务账本扩展入账服务：私有单物品合同 90 天增量缓存入账与工业多级自产级联成本补录。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from core.container import get_container
from core.logger import log
from domain.formulas import calc_material_for_runs
from services.esi import esi_oauth_resources as _rs
from services.esi import esi_oauth_tokens as _tk
from services.esi import esi_wallet_archive as archive_svc

_CONTRACT_LOOKBACK_DAYS = 90
_CONTRACT_FETCH_LIMIT = 200
_MFG_REACTION_ACTIVITIES = frozenset({1, 9, 11})
_ACT_ID_TO_NAME = {1: "manufacturing", 9: "reaction", 11: "reaction"}


def parse_single_item_contract(
    contract: Mapping[str, Any],
    items: Sequence[Mapping[str, Any]],
    *,
    owner_type: str,
    owner_id: int,
    owned_entity_ids: set[int],
) -> dict[str, Any] | None:
    """校验并解析单物品已完成 `item_exchange` 合同，返回 `buy`/`sell` 入账记录或 `None`。

    必检 3 项：
    1. 内部互转剔除：`issuer_id` 与 `acceptor_id` 均在 `owned_entity_ids` 时拒绝；
    2. BPC 与方向一致性：跳过含 `is_blueprint_copy=True` 的合同，要求全部明细同 `is_included` 且仅 1 种 `type_id`；
    3. 双向金额判定：结合 `price`（接单方付钱）与 `reward`（发单方付钱，反向收购单）及角色身份区分买卖。
    """
    if str(contract.get("type") or "").lower() != "item_exchange":
        return None
    if str(contract.get("status") or "").lower() != "finished":
        return None
    contract_id = int(contract.get("contract_id") or 0)
    if contract_id <= 0 or not items:
        return None

    issuer_id = int(contract.get("issuer_id") or 0)
    issuer_corp_id = int(contract.get("issuer_corporation_id") or 0)
    acceptor_id = int(contract.get("acceptor_id") or 0)
    is_for_corp = bool(contract.get("for_corporation"))

    issuer_entity = issuer_corp_id if (is_for_corp and issuer_corp_id > 0) else issuer_id
    if issuer_entity in owned_entity_ids and acceptor_id in owned_entity_ids:
        return None

    type_ids: set[int] = set()
    included_flags: set[bool] = set()
    total_qty = 0
    for it in items:
        if bool(it.get("is_blueprint_copy")):
            return None
        tid = int(it.get("type_id") or 0)
        qty = int(it.get("quantity") or 0)
        if tid <= 0 or qty <= 0:
            continue
        type_ids.add(tid)
        included_flags.add(bool(it.get("is_included", True)))
        total_qty += qty

    if len(type_ids) != 1 or len(included_flags) != 1 or total_qty <= 0:
        return None

    type_id = next(iter(type_ids))
    is_included = next(iter(included_flags))
    price = float(contract.get("price") or 0.0)
    reward = float(contract.get("reward") or 0.0)
    is_issuer = (issuer_entity == int(owner_id)) or (issuer_id in owned_entity_ids and owner_type == "character")

    if price > 0 and reward == 0:
        # 发单方给物品收 price（若发单方是自己 -> sell；若接单方是自己 -> buy）
        if is_included:
            direction = "sell" if is_issuer else "buy"
        else:
            direction = "buy" if is_issuer else "sell"
        gross = price
    elif reward > 0 and price == 0:
        # 反向收购单：发单方付 reward 买物品（若发单方是自己 -> buy；否则 -> sell）
        direction = "buy" if is_issuer else "sell"
        gross = reward
    else:
        return None

    date_iso = str(contract.get("date_completed") or contract.get("date_issued") or "")
    unit_price = gross / float(total_qty)
    counterparty = acceptor_id if is_issuer else issuer_entity
    return {
        "contract_id": contract_id,
        "owner_type": owner_type,
        "owner_id": int(owner_id),
        "direction": direction,
        "type_id": type_id,
        "quantity": total_qty,
        "unit_price": unit_price,
        "gross": gross,
        "date_iso": date_iso,
        "counterparty_id": counterparty,
    }


def _ensure_contract_cache_table(conn: Any) -> None:
    archive_svc.ensure_financial_ledger_tables(conn)


def sync_private_single_item_contracts(
    *,
    owned_entity_ids: set[int],
    include_corp: bool = True,
) -> dict[str, Any]:
    """同步最近 90 天内（单次最多 200 条明细）的个人/军团已完成单物品合同并幂等入账。"""
    rows = _tk.list_token_rows()
    if not rows:
        return {"ok": True, "contracts_added": 0, "items_fetched": 0, "missing_corp_contracts_scope": False}

    cutoff_iso = (datetime.now(UTC) - timedelta(days=_CONTRACT_LOOKBACK_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fetched_count = 0
    lots_to_write: list[tuple[Any, ...]] = []
    txs_to_write: list[tuple[Any, ...]] = []
    missing_corp_scope_corps: set[int] = set()
    missing_corp_scope_unknown = False
    corp_seen: set[int] = set()

    db = get_container().db
    with db.connect("user") as conn:
        _ensure_contract_cache_table(conn)
        cached_map: dict[int, list[dict[str, Any]]] = {}
        for r in conn.execute("SELECT contract_id, items_json FROM private_contract_items_cache").fetchall():
            try:
                cached_map[int(r[0])] = json.loads(str(r[1] or "[]"))
            except ValueError:
                cached_map[int(r[0])] = []

    def _process_contracts(
        contracts: list[dict[str, Any]],
        *,
        owner_type: str,
        owner_id: int,
        is_corp: bool,
        char_id: int,
    ) -> None:
        nonlocal fetched_count
        new_cache_rows: list[tuple[Any, ...]] = []
        for c in contracts:
            if str(c.get("type") or "").lower() != "item_exchange":
                continue
            if str(c.get("status") or "").lower() != "finished":
                continue
            done_at = str(c.get("date_completed") or "")
            if done_at and done_at < cutoff_iso:
                continue
            cid = int(c.get("contract_id") or 0)
            if cid <= 0:
                continue
            if cid in cached_map:
                items = cached_map[cid]
            else:
                if fetched_count >= _CONTRACT_FETCH_LIMIT:
                    continue
                res = _rs.fetch_private_contract_items(cid, is_corp=is_corp, character_id=char_id)
                if not res.get("ok"):
                    continue
                items = list(res.get("items") or [])
                fetched_count += 1
                cached_map[cid] = items
                new_cache_rows.append(
                    (cid, owner_type, owner_id, json.dumps(items, ensure_ascii=False), datetime.now(UTC).isoformat())
                )

            parsed = parse_single_item_contract(
                c,
                items,
                owner_type=owner_type,
                owner_id=owner_id,
                owned_entity_ids=owned_entity_ids,
            )
            if not parsed:
                continue
            if parsed["direction"] == "buy":
                lots_to_write.append(
                    (
                        owner_type,
                        owner_id,
                        parsed["type_id"],
                        float(parsed["quantity"]),
                        parsed["unit_price"],
                        "single_item_contract",
                        cid,
                        parsed["date_iso"],
                    )
                )
            else:
                txs_to_write.append(
                    (
                        owner_type,
                        owner_id,
                        1,
                        -cid,
                        parsed["date_iso"],
                        parsed["type_id"],
                        int(parsed["quantity"]),
                        parsed["unit_price"],
                        0,
                        int(c.get("start_location_id") or 0),
                        int(parsed["counterparty_id"]),
                        0,
                        0,
                    )
                )

        if new_cache_rows:
            with db.connect("user") as conn:
                _ensure_contract_cache_table(conn)
                conn.executemany(
                    "INSERT OR IGNORE INTO private_contract_items_cache "
                    "(contract_id, owner_type, owner_id, items_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
                    new_cache_rows,
                )
                conn.commit()

    for trow in rows:
        char_id = int(trow.get("character_id") or 0)
        if char_id <= 0:
            continue
        p_res = _rs.fetch_character_contracts(char_id)
        if p_res.get("ok"):
            _process_contracts(
                list(p_res.get("items") or []),
                owner_type="character",
                owner_id=char_id,
                is_corp=False,
                char_id=char_id,
            )
        if include_corp:
            c_res = _rs.fetch_corp_contracts(char_id)
            if c_res.get("ok"):
                corp_id = int(c_res.get("corporation_id") or 0)
                if corp_id > 0 and corp_id not in corp_seen:
                    corp_seen.add(corp_id)
                    _process_contracts(
                        list(c_res.get("items") or []),
                        owner_type="corporation",
                        owner_id=corp_id,
                        is_corp=True,
                        char_id=char_id,
                    )
            elif c_res.get("error_code") == "missing_scope":
                miss_cid = int(c_res.get("corporation_id") or 0)
                if miss_cid > 0:
                    missing_corp_scope_corps.add(miss_cid)
                else:
                    missing_corp_scope_unknown = True

    missing_corp_scope = any(c not in corp_seen for c in missing_corp_scope_corps) or (
        missing_corp_scope_unknown and not corp_seen
    )

    added = 0
    with db.connect("user") as conn:
        _ensure_contract_cache_table(conn)
        if lots_to_write:
            conn.executemany(
                """
                INSERT OR IGNORE INTO cost_lot_entries (
                    owner_type, owner_id, type_id, quantity, unit_cost,
                    manual_unit_cost, source_kind, source_ref_id,
                    included_job_tax, cost_basis, is_ignored, occurred_at
                ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, 0, 'actual', 0, ?)
                """,
                lots_to_write,
            )
            added += len(lots_to_write)
        if txs_to_write:
            conn.executemany(
                """
                INSERT OR IGNORE INTO wallet_transactions_archive (
                    owner_type, owner_id, division, transaction_id, date_iso,
                    type_id, quantity, unit_price, is_buy, location_id,
                    client_id, journal_ref_id, is_internal_transfer, is_ignored
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                txs_to_write,
            )
            added += len(txs_to_write)
        conn.commit()

    return {
        "ok": True,
        "contracts_added": added,
        "items_fetched": fetched_count,
        "missing_corp_contracts_scope": missing_corp_scope,
    }


def _load_bp_meta(
    bp_ids: set[int],
) -> tuple[dict[tuple[int, str], tuple[int, int]], dict[tuple[int, str], list[tuple[int, int]]]]:
    """查询 `blueprint.db` 返回产出倍率 `(product_type_id, unit_qty)` 与原料列表 `[(mat_tid, qty)]`。"""
    products: dict[tuple[int, str], tuple[int, int]] = {}
    materials: dict[tuple[int, str], list[tuple[int, int]]] = {}
    if not bp_ids:
        return products, materials
    ids = sorted(i for i in bp_ids if i > 0)
    try:
        with get_container().db.connect("bp") as conn:
            for start in range(0, len(ids), 400):
                batch = ids[start : start + 400]
                ph = ",".join("?" for _ in batch)
                for row in conn.execute(
                    f"SELECT blueprint_type_id, activity, product_type_id, quantity "
                    f"FROM blueprint_products WHERE blueprint_type_id IN ({ph})",
                    tuple(batch),
                ).fetchall():
                    products[(int(row[0]), str(row[1] or "manufacturing"))] = (
                        int(row[2] or 0),
                        max(1, int(row[3] or 1)),
                    )
                for row in conn.execute(
                    f"SELECT blueprint_type_id, activity, material_type_id, quantity "
                    f"FROM blueprint_materials WHERE blueprint_type_id IN ({ph})",
                    tuple(batch),
                ).fetchall():
                    materials.setdefault((int(row[0]), str(row[1] or "manufacturing")), []).append(
                        (int(row[2] or 0), max(0, int(row[3] or 0)))
                    )
    except Exception:
        log.debug("读取 blueprint.db 产出倍率与 BOM 跳过", exc_info=True)
    return products, materials


def _apply_me_qty(base_qty: int, runs: int, me_level: int) -> int:
    """复用 domain.formulas.calc_material_for_runs 计算含 ME 减免的制造耗料量。"""
    return int(calc_material_for_runs(int(base_qty), me_level=int(me_level), runs=max(1, int(runs))))


def compute_industrial_backfill_lots(
    jobs: Sequence[Mapping[str, Any]],
    *,
    bound_job_ids: set[int],
    bp_products: Mapping[tuple[int, str], tuple[int, int]],
    bp_materials: Mapping[tuple[int, str], list[tuple[int, int]]],
    bp_me_map: Mapping[int, int],
    job_tax_map: Mapping[int, float],
    ref_prices: Mapping[int, float],
    existing_pool_avg: Mapping[int, float] | None = None,
) -> list[tuple[Any, ...]]:
    """纯函数：按 `end_date` 正序为未绑定已完成 ESI 制造/反应任务生成成品入库与原料扣减批次。"""
    pool_avg: dict[int, float] = {int(k): float(v) for k, v in (existing_pool_avg or {}).items()}
    pool_qty: dict[int, float] = {}
    out: list[tuple[Any, ...]] = []

    eligible = [
        j
        for j in jobs
        if str(j.get("status") or "").lower() == "delivered"
        and int(j.get("activity_id") or 0) in _MFG_REACTION_ACTIVITIES
        and int(j.get("job_id") or 0) > 0
        and int(j.get("job_id") or 0) not in bound_job_ids
    ]
    eligible.sort(key=lambda j: str(j.get("end_date") or ""))

    for j in eligible:
        job_id = int(j["job_id"])
        act_id = int(j.get("activity_id") or 1)
        act_name = _ACT_ID_TO_NAME.get(act_id, "manufacturing")
        bp_tid = int(j.get("blueprint_type_id") or 0)
        runs = max(1, int(j.get("runs") or 1))
        end_date = str(j.get("end_date") or j.get("start_date") or "")
        owner_type = str(j.get("owner_type") or ("corporation" if j.get("source") == "corp" else "character"))
        owner_id = int(j.get("owner_id") or j.get("installer_id") or 0)

        prod_info = bp_products.get((bp_tid, act_name))
        prod_tid = int(j.get("product_type_id") or (prod_info[0] if prod_info else 0))
        unit_yield = prod_info[1] if prod_info else 1
        output_qty = unit_yield * runs
        if prod_tid <= 0 or output_qty <= 0:
            continue

        me_level = int(bp_me_map.get(bp_tid, 0))
        mats = bp_materials.get((bp_tid, act_name), [])
        mat_cost_total = 0.0
        for m_tid, base_qty in mats:
            if m_tid <= 0 or base_qty <= 0:
                continue
            consume_qty = _apply_me_qty(base_qty, runs, me_level)
            if consume_qty <= 0:
                continue
            unit_px = float(pool_avg.get(m_tid) or ref_prices.get(m_tid) or 0.0)
            mat_cost_total += consume_qty * unit_px
            out.append(
                (
                    owner_type,
                    owner_id,
                    m_tid,
                    -float(consume_qty),
                    unit_px,
                    "esi_job_bom_consume",
                    job_id,
                    0.0,
                    "bom_estimated",
                    end_date,
                )
            )
            if m_tid in pool_qty:
                pool_qty[m_tid] = max(0.0, pool_qty[m_tid] - float(consume_qty))

        job_tax = float(job_tax_map.get(job_id) or j.get("cost") or 0.0)
        total_cost = mat_cost_total + max(0.0, job_tax)
        unit_cost = total_cost / float(output_qty)

        prev_q = pool_qty.get(prod_tid, 0.0)
        prev_avg = pool_avg.get(prod_tid, 0.0)
        new_q = prev_q + float(output_qty)
        pool_qty[prod_tid] = new_q
        pool_avg[prod_tid] = (prev_q * prev_avg + total_cost) / new_q if new_q > 0 else unit_cost

        out.append(
            (
                owner_type,
                owner_id,
                prod_tid,
                float(output_qty),
                unit_cost,
                "esi_job_bom_backfill",
                job_id,
                max(0.0, job_tax),
                "bom_estimated",
                end_date,
            )
        )
    return out


def _load_market_ref_prices_local(type_ids: set[int]) -> dict[int, float]:
    """从 `market.db` 批量读取 Jita 参考价（零反向依赖 `financial_ledger_service`）。"""
    if not type_ids:
        return {}
    prices: dict[int, float] = {}
    ids = sorted(tid for tid in type_ids if tid > 0)
    try:
        with get_container().db.connect("mkt") as conn:
            for start in range(0, len(ids), 400):
                batch = ids[start : start + 400]
                ph = ",".join("?" for _ in batch)
                for row in conn.execute(
                    f"SELECT type_id, sell_price, buy_price FROM market_prices "
                    f"WHERE region_id = 10000002 AND type_id IN ({ph})",
                    tuple(batch),
                ).fetchall():
                    tid = int(row[0] or 0)
                    px = float(row[1] or row[2] or 0.0)
                    if tid > 0 and px > 0:
                        prices[tid] = px
    except Exception:
        log.debug("读取 Jita 参考价失败，工业补录回落为 0", exc_info=True)
    return prices


def backfill_industrial_cost_lots(*, include_corp: bool = True) -> dict[str, Any]:
    """同步已完成 ESI 工业任务并按 `end_date` 正序级联补录成本池与耗料扣减批次。

    对于已绑定本地计划的作业：
    - 若本地已写入 `local_plan_output` 批次，直接跳过防重；
    - 若本地计划有有效 `material_cost_snapshot`，优先按精确快照写入 `local_plan_output`；
    - 若本地计划既无批次也无快照（如从 ESI 认领的空壳计划），降级走 BOM 级联估算补录。
    """
    from services.market.financial_cost_bridge import LOCAL_PLAN_SOURCE_KIND, record_local_plan_cost_lot

    db = get_container().db
    job_to_plan: dict[int, int] = {}
    recorded_plan_ids: set[int] = set()
    plan_meta_map: dict[int, dict[str, Any]] = {}
    with db.connect("user") as conn:
        archive_svc.ensure_financial_ledger_tables(conn)
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='plan_esi_job_bindings'").fetchone():
            for jid, pid in conn.execute("SELECT job_id, plan_id FROM plan_esi_job_bindings").fetchall():
                if jid and pid:
                    job_to_plan[int(jid)] = int(pid)
        for r in conn.execute(
            "SELECT source_ref_id FROM cost_lot_entries WHERE source_kind = ?",
            (LOCAL_PLAN_SOURCE_KIND,),
        ).fetchall():
            if r[0]:
                recorded_plan_ids.add(int(r[0]))
        if (
            job_to_plan
            and conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='production_plans'").fetchone()
        ):
            pids = sorted(set(job_to_plan.values()))
            for start in range(0, len(pids), 400):
                batch = pids[start : start + 400]
                ph = ",".join("?" for _ in batch)
                for row in conn.execute(
                    f"SELECT id, product_type_id, runs, parallels, activity, "
                    f"COALESCE(material_cost_snapshot, ''), COALESCE(installation_fee, 0), "
                    f"COALESCE(completed_at, '') FROM production_plans WHERE id IN ({ph})",
                    tuple(batch),
                ).fetchall():
                    plan_meta_map[int(row[0])] = {
                        "id": int(row[0]),
                        "product_type_id": int(row[1] or 0),
                        "runs": max(1, int(row[2] or 1)),
                        "parallels": max(1, int(row[3] or 1)),
                        "activity": str(row[4] or "manufacturing"),
                        "material_cost_snapshot": str(row[5] or ""),
                        "installation_fee": float(row[6] or 0.0),
                        "completed_at": str(row[7] or ""),
                    }
        bp_me_map: dict[int, int] = {}
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_blueprints'").fetchone():
            for r in conn.execute(
                "SELECT blueprint_type_id, MAX(me_level) FROM user_blueprints GROUP BY blueprint_type_id"
            ).fetchall():
                if r[0]:
                    bp_me_map[int(r[0])] = int(r[1] or 0)
        job_tax_map: dict[int, float] = {}
        for r in conn.execute(
            "SELECT context_id, SUM(ABS(amount)) FROM wallet_journal_archive "
            "WHERE ref_type = 'industry_job_tax' AND context_id > 0 GROUP BY context_id"
        ).fetchall():
            job_tax_map[int(r[0])] = float(r[1] or 0.0)

    jobs_by_id: dict[int, dict[str, Any]] = {}
    corp_jobs_seen: set[int] = set()
    for trow in _tk.list_token_rows():
        cid = int(trow.get("character_id") or 0)
        if cid <= 0:
            continue
        p_res = _rs.fetch_personal_industry_jobs(cid, include_completed=True)
        if p_res.get("ok"):
            for j in p_res.get("items") or []:
                jid = int(j.get("job_id") or 0)
                if jid > 0 and jid not in jobs_by_id:
                    jobs_by_id[jid] = {**j, "owner_type": "character", "owner_id": cid, "source": "personal"}
        if include_corp:
            c_res = _rs.fetch_corp_industry_jobs(cid, include_completed=True)
            if c_res.get("ok"):
                corp_id = int(c_res.get("corporation_id") or 0)
                if corp_id > 0 and corp_id not in corp_jobs_seen:
                    corp_jobs_seen.add(corp_id)
                    for j in c_res.get("items") or []:
                        jid = int(j.get("job_id") or 0)
                        if jid > 0:
                            jobs_by_id[jid] = {**j, "owner_type": "corporation", "owner_id": corp_id, "source": "corp"}

    all_jobs: list[dict[str, Any]] = list(jobs_by_id.values())

    if not all_jobs:
        return {"ok": True, "jobs_backfilled": 0}

    bp_ids = {int(j.get("blueprint_type_id") or 0) for j in all_jobs if int(j.get("blueprint_type_id") or 0) > 0}
    bp_products, bp_materials = _load_bp_meta(bp_ids)

    bound_job_ids: set[int] = set()
    plan_lots_added = 0
    with db.connect("user") as conn:
        for j in all_jobs:
            if str(j.get("status") or "").lower() != "delivered":
                continue
            jid = int(j.get("job_id") or 0)
            pid = job_to_plan.get(jid)
            if not pid:
                continue
            if pid in recorded_plan_ids:
                bound_job_ids.add(jid)
                continue
            pmeta = plan_meta_map.get(pid)
            if not pmeta:
                continue
            raw_snap = str(pmeta.get("material_cost_snapshot") or "").strip()
            snap_total = 0.0
            if raw_snap:
                try:
                    snap_obj = json.loads(raw_snap)
                    if isinstance(snap_obj, dict):
                        snap_total = float(snap_obj.get("total") or 0.0)
                except (ValueError, TypeError):
                    snap_total = 0.0
            if snap_total <= 0:
                continue
            bp_tid_j = int(j.get("blueprint_type_id") or 0)
            act_name_j = _ACT_ID_TO_NAME.get(int(j.get("activity_id") or 1), "manufacturing")
            prod_info = bp_products.get((bp_tid_j, act_name_j))
            unit_yield = max(1, int(prod_info[1])) if prod_info else 1
            prod_tid = int(pmeta["product_type_id"] or j.get("product_type_id") or (prod_info[0] if prod_info else 0))
            qty = max(1, pmeta["runs"] * pmeta["parallels"]) * unit_yield
            inst_fee = max(0.0, float(pmeta["installation_fee"] or 0.0))
            unit_cost = (snap_total + inst_fee) / float(qty)
            occurred = str(pmeta.get("completed_at") or j.get("end_date") or j.get("start_date") or "")
            if record_local_plan_cost_lot(
                conn,
                plan_id=pid,
                product_type_id=prod_tid,
                quantity=float(qty),
                unit_cost=unit_cost,
                installation_fee=inst_fee,
                occurred_at=occurred or None,
                invalidate_cache=False,
            ):
                recorded_plan_ids.add(pid)
                bound_job_ids.add(jid)
                plan_lots_added += 1
        if plan_lots_added > 0:
            conn.commit()
    if plan_lots_added > 0:
        from services.market.financial_cost_bridge import _invalidate_ledger_cache_safe

        _invalidate_ledger_cache_safe()

    mat_tids = {m_tid for mlist in bp_materials.values() for m_tid, _q in mlist if m_tid > 0}

    ref_prices = _load_market_ref_prices_local(mat_tids)
    rows_to_insert = compute_industrial_backfill_lots(
        all_jobs,
        bound_job_ids=bound_job_ids,
        bp_products=bp_products,
        bp_materials=bp_materials,
        bp_me_map=bp_me_map,
        job_tax_map=job_tax_map,
        ref_prices=ref_prices,
    )
    if rows_to_insert:
        with db.connect("user") as conn:
            archive_svc.ensure_financial_ledger_tables(conn)
            conn.executemany(
                """
                INSERT OR IGNORE INTO cost_lot_entries (
                    owner_type, owner_id, type_id, quantity, unit_cost,
                    manual_unit_cost, source_kind, source_ref_id,
                    included_job_tax, cost_basis, is_ignored, occurred_at
                ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, 0, ?)
                """,
                rows_to_insert,
            )
            conn.commit()
    return {"ok": True, "jobs_backfilled": len(rows_to_insert) + plan_lots_added}
