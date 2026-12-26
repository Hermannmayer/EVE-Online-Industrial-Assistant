"""阶段 3 回归测试：仓储管理（机库/蓝图/导入/成本）与工业生产（树表/甘特/并行/完成/启动器/采购/研究）全闭环。"""

from __future__ import annotations

from typing import Any

import pytest

pytestmark = pytest.mark.web_api


def _create_default_hangar(client: Any) -> int:
    resp = client.get("/api/inventory/hangars")
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) >= 1
    first = items[0]
    assert first.get("name")
    assert "display_label" in first
    assert "system_name" in first
    return int(first["id"])


def _create_second_hangar(isolated_web_env: dict[str, Any], name: str = "备料二号库") -> int:
    db = isolated_web_env["db"]
    with db.write_transaction("user") as conn:
        cur = conn.execute(
            "INSERT INTO hangars (name, solar_system_id) VALUES (?, ?)",
            (name, 30000142),
        )
        return int(cur.lastrowid)


def _create_rifter_plan(
    client: Any,
    hangar_id: int,
    *,
    runs: int = 10,
    parallels: int = 2,
) -> dict[str, Any]:
    resp = client.post(
        "/api/industry/plans",
        json={
            "product_type_id": 587,
            "product_name": "裂谷级",
            "blueprint_type_id": 787,
            "activity": "manufacturing",
            "runs": runs,
            "parallels": parallels,
            "me_level": 0,
            "te_level": 0,
            "mat_hub": "Jita",
            "sell_hub": "Jita",
            "mat_hangar_id": hangar_id,
            "deposit_hangar_id": hangar_id,
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return dict(resp.json())


def test_storage_hangars_items_and_batch_ops(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    hid1 = _create_default_hangar(client)
    hid2 = _create_second_hangar(isolated_web_env)

    # 入库两种材料（其中一种单价高于市价或常规数量）
    r1 = client.post(
        "/api/inventory/items",
        json={"hangar_id": hid1, "type_id": 34, "quantity": 50000, "cost_price": 4.2},
    )
    assert r1.status_code == 200, r1.text
    r2 = client.post(
        "/api/inventory/items",
        json={"hangar_id": hid1, "type_id": 35, "quantity": 10000, "cost_price": 9.0},
    )
    assert r2.status_code == 200, r2.text

    items_resp = client.get(f"/api/inventory/items?hangar_id={hid1}")
    assert items_resp.status_code == 200, items_resp.text
    data = items_resp.json()
    assert "sell_total_value" in data
    assert "book_total_cost" in data
    assert "unreliable_count" in data
    assert "unreliable_value" in data
    rows = data["items"]
    assert len(rows) == 2
    tri = next(r for r in rows if r["type_id"] == 34)
    for key in (
        "id",
        "type_id",
        "name",
        "quantity",
        "cost_price",
        "plan_usage",
        "plan_remain",
        "shortage",
        "tied_capital",
        "sell_total",
        "price_credible",
    ):
        assert key in tri, f"缺少机库 10 列字段: {key}"

    item_ids = [r["id"] for r in rows]

    # batch-cost: manual 模式
    bc_manual = client.post(
        "/api/inventory/items/batch-cost",
        json={"mode": "manual", "items": [{"id": tri["id"], "cost_price": 4.5}]},
    )
    assert bc_manual.status_code == 200, bc_manual.text
    assert bc_manual.json()["updated"] == 1

    # batch-cost: market 模式（Jita sell * 1.1 -> 三钛 5.0 * 1.1 = 5.5）
    bc_mkt = client.post(
        "/api/inventory/items/batch-cost",
        json={"mode": "market", "item_ids": [tri["id"]], "hub": "Jita", "price_type": "sell", "multiplier": 1.1},
    )
    assert bc_mkt.status_code == 200, bc_mkt.text
    assert bc_mkt.json()["updated"] == 1
    assert "skipped_names" in bc_mkt.json()

    after = client.get(f"/api/inventory/items?hangar_id={hid1}").json()["items"]
    tri_after = next(r for r in after if r["type_id"] == 34)
    assert tri_after["cost_price"] == pytest.approx(5.5, rel=1e-3)

    # batch-move 到二号机库，再 batch-delete
    mv = client.post(
        "/api/inventory/items/batch-move",
        json={"item_ids": [item_ids[0]], "target_hangar_id": hid2},
    )
    assert mv.status_code == 200, mv.text
    hid2_items = client.get(f"/api/inventory/items?hangar_id={hid2}").json()["items"]
    assert len(hid2_items) == 1

    dl = client.post("/api/inventory/items/batch-delete", json={"item_ids": [hid2_items[0]["id"]]})
    assert dl.status_code == 200, dl.text
    assert client.get(f"/api/inventory/items?hangar_id={hid2}").json()["items"] == []


def test_storage_import_full_missing_row_and_wallet(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    hid1 = _create_default_hangar(client)
    hid2 = _create_second_hangar(isolated_web_env)

    # 预置：三钛合金（即将被 full 模式视为 missing_row）
    assert (
        client.post(
            "/api/inventory/items",
            json={"hangar_id": hid1, "type_id": 34, "quantity": 1000, "cost_price": 4.0},
        ).status_code
        == 200
    )

    # full 模式粘贴只包含类银超金属 + 裂谷级蓝图（蓝图应被过滤）
    clip_text = "Pyerite\t2000\tMineral\nRifter Blueprint\t1\tBlueprint"
    prev = client.post(
        "/api/inventory/import/preview",
        json={"hangar_id": hid1, "mode": "full", "text": clip_text},
    )
    assert prev.status_code == 200, prev.text
    pdata = prev.json()
    p_rows = pdata["items"]
    type_ids = {r["type_id"] for r in p_rows}
    assert 35 in type_ids
    assert 34 in type_ids, "full 模式必须保留缺失行 missing_row"
    assert 787 not in type_ids, "物料导入必须过滤蓝图"
    tri_row = next(r for r in p_rows if r["type_id"] == 34)
    assert tri_row.get("action") == "delete" and tri_row.get("missing") is True and tri_row.get("delta") == -1000

    # 应用导入（携带跨机库转移来源）
    apply_rows = [dict(r, selected=True, source_hangar_id=hid2) for r in p_rows if r["type_id"] == 35]
    app_resp = client.post(
        "/api/inventory/import/apply",
        json={"hangar_id": hid1, "mode": "full", "items": apply_rows},
    )
    assert app_resp.status_code == 200, app_resp.text
    assert "changes" in app_resp.json()

    # 钱包交易记录粘贴预览 & 应用
    wallet_text = "2026.12.24 10:00\tTritanium\t4.5 ISK\t500\t-2250 ISK\tBuy\tJita"
    wp = client.post(
        "/api/inventory/import/wallet-preview",
        json={"hangar_id": hid1, "text": wallet_text},
    )
    assert wp.status_code == 200, wp.text
    wp_items = wp.json().get("items") or []
    wa = client.post(
        "/api/inventory/import/wallet-apply",
        json={"hangar_id": hid1, "items": wp_items},
    )
    assert wa.status_code == 200, wa.text


def test_storage_blueprints_14_cols_validation_and_blocked_import(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    hid = _create_default_hangar(client)

    # 创建 BPO 与 BPC
    bpo_resp = client.post(
        "/api/inventory/blueprints",
        json={
            "hangar_id": hid,
            "blueprint_type_id": 787,
            "is_bpo": True,
            "me_level": 10,
            "te_level": 20,
            "runs": 0,
            "quantity": 1,
        },
    )
    assert bpo_resp.status_code == 200, bpo_resp.text
    bpo_id = int(bpo_resp.json()["id"])

    bpc_resp = client.post(
        "/api/inventory/blueprints",
        json={
            "hangar_id": hid,
            "blueprint_type_id": 787,
            "is_bpo": False,
            "me_level": 2,
            "te_level": 4,
            "runs": 5,
            "quantity": 1,
        },
    )
    assert bpc_resp.status_code == 200, bpc_resp.text
    bpc_id = int(bpc_resp.json()["id"])

    # BPO/BPC runs 合法性校验
    bad_bpc = client.patch(f"/api/inventory/blueprints/{bpc_id}", json={"runs": 0})
    assert bad_bpc.status_code == 400
    ok_bpo = client.patch(f"/api/inventory/blueprints/{bpo_id}", json={"runs": 99})
    assert ok_bpo.status_code == 200

    # 14 列与 summary 核验
    bp_list = client.get(f"/api/inventory/blueprints?hangar_id={hid}")
    assert bp_list.status_code == 200, bp_list.text
    bp_data = bp_list.json()
    assert bp_data["summary"]["total"] == 2
    assert bp_data["summary"]["bpo"] == 1
    assert bp_data["summary"]["bpc"] == 1
    assert bp_data["items"], "应返回蓝图条目"
    row = bp_data["items"][0]
    for col in ("blueprint_type_id", "name", "is_bpo", "me_level", "te_level", "product_name", "material_cost"):
        assert col in row, f"缺少蓝图 14 列字段: {col}"

    # auto-fill-cost 与 add-to-plan
    afc = client.post("/api/inventory/blueprints/auto-fill-cost", json={"blueprint_ids": [bpc_id], "hangar_id": hid})
    assert afc.status_code == 200, afc.text

    atp = client.post(
        "/api/inventory/blueprints/add-to-plan",
        json={"blueprint_ids": [bpo_id], "activity": "manufacturing", "runs": 10, "hangar_id": hid},
    )
    assert atp.status_code == 200, atp.text
    plan_id = int(atp.json()["plan_ids"][0])

    # 将该 BPO 绑定至计划以验证全量蓝图导入的 blocked 保护
    bind = client.put(f"/api/industry/plans/{plan_id}/blueprints", json={"blueprint_ids": [bpo_id]})
    assert bind.status_code == 200, bind.text

    # full 模式蓝图导入：仅传入材料行（不含已有蓝图）→ 待下线计划占用的 BPO 进入待删并标记 pending_occupied
    imp_prev = client.post(
        "/api/inventory/blueprints/import/preview",
        json={"hangar_id": hid, "mode": "full", "text": "Tritanium\t10\tMineral"},
    )
    assert imp_prev.status_code == 200, imp_prev.text
    prev_items = imp_prev.json()["items"]
    pending_rows = [it for it in prev_items if it.get("pending_occupied_count", 0) > 0]
    assert pending_rows, f"待下线计划占用的蓝图必须进入待删并标记 pending_occupied: {prev_items}"
    assert all(not it.get("blocked") for it in pending_rows), f"待下线占用可被覆盖，不应 blocked: {pending_rows}"

    imp_apply = client.post(
        "/api/inventory/blueprints/import/apply",
        json={"hangar_id": hid, "mode": "full", "items": prev_items},
    )
    assert imp_apply.status_code == 200, imp_apply.text
    assert "changes" in imp_apply.json(), "导入应用应返回蓝图变更字段"


def test_industry_plans_gantt_startable_price_settings_and_bindings(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    hid = _create_default_hangar(client)
    _create_rifter_plan(client, hid, runs=10, parallels=2)

    # 放入足够原料以便反查可开工与物料覆盖率
    client.post("/api/inventory/items", json={"hangar_id": hid, "type_id": 34, "quantity": 500000, "cost_price": 4.0})
    client.post("/api/inventory/items", json={"hangar_id": hid, "type_id": 35, "quantity": 500000, "cost_price": 8.0})
    client.post(
        "/api/inventory/blueprints",
        json={
            "hangar_id": hid,
            "blueprint_type_id": 787,
            "is_bpo": False,
            "me_level": 2,
            "te_level": 4,
            "runs": 10,
            "quantity": 1,
        },
    )

    # GET /plans 含 20 列字段与 stats
    plans_resp = client.get("/api/industry/plans")
    assert plans_resp.status_code == 200, plans_resp.text
    pdata = plans_resp.json()
    assert len(pdata["items"]) == 1
    assert pdata["stats"]["total"] == 1
    row = pdata["items"][0]
    for col in (
        "remaining_sec",
        "remaining_text",
        "make_cost",
        "market_margin",
        "personal_margin",
        "daily_output",
        "material_status",
        "indent",
        "activity_label",
        "materials_ready",
    ):
        assert col in row, f"缺少 20 列字段: {col}"
    # 单件自制成本分母应为单轮产出而非作业数（裂谷级 1 轮产出 1 件，成本 > 0 且应远高于 1000 ISK）
    assert float(row["make_cost"] or 0) > 10000

    plan_id = int(row["id"])

    # GET /gantt
    gantt = client.get("/api/industry/gantt")
    assert gantt.status_code == 200, gantt.text
    gdata = gantt.json()
    assert len(gdata["rows"]) == 1
    assert "axis_start_ms" in gdata
    assert gdata["total_hours"] >= 1

    # GET /startable & POST /startable/fill
    st = client.get(f"/api/industry/startable?hangar_id={hid}&only_startable=false")
    assert st.status_code == 200, st.text
    fill_resp = client.post(
        "/api/industry/startable/fill",
        json={
            "hangar_id": hid,
            "deposit_hangar_id": hid,
            "items": [
                {
                    "product_type_id": 587,
                    "name": "裂谷级",
                    "blueprint_type_id": 787,
                    "me_level": 0,
                    "te_level": 0,
                    "runs": 2,
                    "parallels": 1,
                }
            ],
        },
    )
    assert fill_resp.status_code == 200, fill_resp.text
    assert fill_resp.json()["created"] == 1

    # 价格源 GET/PATCH/refresh/save
    ps_get = client.get("/api/industry/price-settings")
    assert ps_get.status_code == 200, ps_get.text
    ps_patch = client.patch("/api/industry/price-settings", json={"mat_hub": "Amarr", "mat_mult": 0.95})
    assert ps_patch.status_code == 200, ps_patch.text
    assert ps_patch.json()["mat_hub"] == "Amarr"
    assert client.post("/api/industry/refresh-prices", json={"fetch_remote": False}).status_code == 200
    assert client.post("/api/industry/save-prices").status_code == 200

    # 蓝图绑定选择器 GET/PUT & BPC 冲突 409（新建未占用的 bpc_free 验证先绑 200 再撞绑 409）
    bp_opts = client.get(f"/api/industry/plans/{plan_id}/blueprints")
    assert bp_opts.status_code == 200, bp_opts.text
    assert len(bp_opts.json()["options"]) >= 1
    bpc_free = client.post(
        "/api/inventory/blueprints",
        json={
            "hangar_id": hid,
            "blueprint_type_id": 787,
            "is_bpo": False,
            "me_level": 2,
            "te_level": 4,
            "runs": 10,
            "quantity": 1,
        },
    ).json()["id"]
    assert (
        client.put(f"/api/industry/plans/{plan_id}/blueprints", json={"blueprint_ids": [bpc_free]}).status_code == 200
    )
    plan2_id = int(fill_resp.json()["plan_ids"][0])
    conflict = client.put(f"/api/industry/plans/{plan2_id}/blueprints", json={"blueprint_ids": [bpc_free]})
    assert conflict.status_code == 409


def test_industry_decompose_parallel_running_protection_and_complete(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    hid = _create_default_hangar(client)
    hid2 = _create_second_hangar(isolated_web_env)

    # 放入充足库存
    client.post("/api/inventory/items", json={"hangar_id": hid, "type_id": 34, "quantity": 2000000, "cost_price": 4.0})
    client.post("/api/inventory/items", json={"hangar_id": hid, "type_id": 35, "quantity": 2000000, "cost_price": 8.0})

    p1 = _create_rifter_plan(client, hid, runs=10, parallels=2)
    p2 = _create_rifter_plan(client, hid, runs=10, parallels=2)
    p1_id = int(p1["id"])
    p2_id = int(p2["id"])

    # 为 mass-parallel 构造母项-子项分组（mass-parallel 按原设计作用于母项组的子组件）
    mother = _create_rifter_plan(client, hid, runs=20, parallels=1)
    mother_id = int(mother["id"])
    db = isolated_web_env["db"]
    with db.write_transaction("user") as conn:
        conn.execute("UPDATE production_plans SET group_number = 99, sub_level = 0 WHERE id = ?", (mother_id,))
        conn.execute(
            "UPDATE production_plans SET group_number = 99, sub_level = 1, source_mother_ids = ?, demand = 20 WHERE id IN (?, ?)",
            (f"[{mother_id}]", p1_id, p2_id),
        )

    # child-parallel preview & apply
    cp_prev = client.post(f"/api/industry/plans/{mother_id}/child-parallel/preview", json={})
    assert cp_prev.status_code == 200, cp_prev.text
    cp_app = client.post(f"/api/industry/plans/{mother_id}/child-parallel/apply", json={"updates": []})
    assert cp_app.status_code == 200, cp_app.text

    # mass-parallel: lines & days 双模式且验证返回子项行
    mp_lines = client.post(
        "/api/industry/plans/mass-parallel/preview",
        json={"plan_ids": [mother_id], "mode": "lines", "param": 6},
    )
    assert mp_lines.status_code == 200, mp_lines.text
    assert len(mp_lines.json()["rows"]) == 2

    mp_days = client.post(
        "/api/industry/plans/mass-parallel/apply",
        json={"plan_ids": [mother_id], "mode": "days", "param": 1},
    )
    assert mp_days.status_code == 200, mp_days.text

    # decompose preview & apply（仅母项可执行拆解；不在 BOM 内的 pending 子项会被 prune）
    assert client.post(f"/api/industry/plans/{p1_id}/decompose/preview", json={}).status_code == 400
    dec_prev = client.post(f"/api/industry/plans/{mother_id}/decompose/preview", json={})
    assert dec_prev.status_code == 200, dec_prev.text
    assert client.post(f"/api/industry/plans/{mother_id}/decompose/apply", json={}).status_code == 200

    # 重建独立 p1 / p2 测 running 态快照保护、mass-parallel 锁定与批量完成
    p1 = _create_rifter_plan(client, hid, runs=10, parallels=2)
    p2 = _create_rifter_plan(client, hid, runs=10, parallels=2)
    p1_id = int(p1["id"])
    p2_id = int(p2["id"])
    with db.write_transaction("user") as conn:
        conn.execute(
            "UPDATE production_plans SET group_number = 99, sub_level = 1, source_mother_ids = ?, demand = 20 WHERE id IN (?, ?)",
            (f"[{mother_id}]", p1_id, p2_id),
        )

    # 启动 p1（allow_bp_short=True），验证 running 态快照保护 & mass-parallel 锁定
    st_start = client.post(
        f"/api/industry/plans/{p1_id}/status",
        json={"action": "start", "allow_short": True, "allow_bp_short": True, "mat_hangar_id": hid},
    )
    assert st_start.status_code == 200, st_start.text

    blocked_patch = client.patch(f"/api/industry/plans/{p1_id}", json={"runs": 99})
    assert blocked_patch.status_code == 400, "运行中计划禁止修改快照字段"
    ok_note = client.patch(f"/api/industry/plans/{p1_id}", json={"notes": "运行中备注可改"})
    assert ok_note.status_code == 200

    mp_locked = client.post(
        "/api/industry/plans/mass-parallel/apply",
        json={"plan_ids": [mother_id], "mode": "lines", "param": 4},
    )
    assert mp_locked.status_code == 200, mp_locked.text
    assert p1_id in mp_locked.json()["skipped_locked"]

    # complete-preflight & complete-batch（将 p1 置为待下线后入库到 hid2）
    assert client.post(f"/api/industry/plans/{p1_id}/status", json={"action": "finish"}).status_code == 200
    pf = client.post("/api/industry/plans/complete-preflight", json={"plan_ids": [p1_id]})
    assert pf.status_code == 200, pf.text
    assert pf.json()["count"] == 1

    cb = client.post(
        "/api/industry/plans/complete-batch",
        json={
            "items": [{"plan_id": p1_id, "deposit_hangar_id": hid2}],
            "allow_bp_short": True,
        },
    )
    assert cb.status_code == 200, cb.text
    assert cb.json()["completed"] == 1

    # reset_for_reuse（针对已完成或待排计划复用重置）
    rr = client.post(f"/api/industry/plans/{p2_id}/status", json={"action": "reset_for_reuse"})
    assert rr.status_code == 200, rr.text

    # launcher 排除完成行并含 5 态字段
    ln = client.get("/api/industry/launcher")
    assert ln.status_code == 200, ln.text
    ln_plans = ln.json()["plans"]
    assert all(p["id"] != p1_id for p in ln_plans), "launcher 必须排除已完成计划"
    p2_ln = next(p for p in ln_plans if p["id"] == p2_id)
    for k in ("action_kind", "action_text", "action_tip", "can_force_start", "bp_short", "blueprint_ready"):
        assert k in p2_ln

    # 采购钱包粘贴导入、物料覆盖率、研究费用
    proc = client.post(
        "/api/industry/procurement/import-wallet",
        json={
            "hangar_id": hid,
            "text": "2026.12.24 10:00\tTritanium\t4.5 ISK\t1000\t-4500 ISK\tBuy\tJita",
        },
    )
    assert proc.status_code == 200, proc.text
    assert "changes" in proc.json()

    cov = client.get(f"/api/industry/hangars/{hid}/material-coverage")
    assert cov.status_code == 200, cov.text
    assert "coverage_pct" in cov.json()

    rc = client.get(
        "/api/industry/blueprints/787/research-cost?solar_system_id=30000142&current_level=0&target_level=10"
    )
    assert rc.status_code == 200, rc.text
    assert "activities" in rc.json()
