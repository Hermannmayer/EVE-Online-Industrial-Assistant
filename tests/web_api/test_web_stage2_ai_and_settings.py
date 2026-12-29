"""阶段 2 回归测试：AI 在线工具循环/提案/取消/压缩/用量 + 启动自检/初始化/人物/机库 CRUD。"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import pytest

from api.routes import ai as ai_route
from services.ai import ai_chat_store, ai_client, ai_settings

pytestmark = pytest.mark.web_api


def _configure_fake_ai(monkeypatch: pytest.MonkeyPatch, *, supports_image: bool = True) -> None:
    cfg = ai_settings.AiConfig(
        provider="openai",
        base_url="https://example.invalid/v1",
        api_key="sk-test-key",
        model="gpt-4o",
        fast_model="gpt-4o-mini",
        protocol="openai",
        supports_image=supports_image,
        context_window=32768,
        price_in=1.0,
        price_out=4.0,
    )
    ai_settings.save_ai_config(cfg)


def test_ai_online_tool_loop_usage_and_prompt_preview(
    isolated_web_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = isolated_web_env["client"]
    tmp_path: Path = isolated_web_env["tmp_path"]
    monkeypatch.setattr(ai_chat_store, "history_path", lambda: str(tmp_path / "ai_chat_history.json"))
    _configure_fake_ai(monkeypatch)

    calls: list[int] = []

    def _fake_chat_stream(self: Any, messages: list[dict[str, Any]], **kwargs: Any) -> ai_client.AiResponse:
        calls.append(len(messages))
        on_delta = kwargs.get("on_delta")
        assert kwargs.get("tools"), "在线模式必须向 chat_stream 注入 tools"
        if len(calls) == 1:
            return ai_client.AiResponse(
                content="",
                reasoning="",
                tool_calls=[
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "market.snapshot", "arguments": '{"type_id": 34}'},
                    }
                ],
                usage=ai_client.AiUsage(prompt_tokens=120, completion_tokens=30),
            )
        if callable(on_delta):
            on_delta("content", "三钛合金当前卖价 5.0 ISK。")
        return ai_client.AiResponse(
            content="三钛合金当前卖价 5.0 ISK。",
            reasoning="",
            tool_calls=[],
            usage=ai_client.AiUsage(prompt_tokens=200, completion_tokens=25),
        )

    monkeypatch.setattr(ai_client.AiClient, "chat_stream", _fake_chat_stream)

    resp = client.post(
        "/api/ai/chat",
        json={
            "message": "查一下三钛合金价格",
            "context": {"page": "query"},
            "context_pills": [{"id": "34", "label": "三钛合金", "type": "item"}],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.text
    assert '"event": "tool_step"' in body or '"type": "tool_step"' in body
    assert "market.snapshot" in body
    assert "三钛合金当前卖价" in body

    usage_resp = client.get("/api/ai/usage")
    assert usage_resp.status_code == 200
    usage = usage_resp.json()
    assert usage["usage_today"]["count"] >= 1
    assert usage["context_tokens"] > 0
    assert usage["context_window"] > 0

    preview = client.get("/api/ai/prompt-preview?page=query")
    assert preview.status_code == 200
    assert preview.json()["tool_count"] >= 5
    assert preview.json()["system_prompt"]


def test_ai_proposals_apply_idempotent_undo_and_multibuy(
    isolated_web_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = isolated_web_env["client"]
    tmp_path: Path = isolated_web_env["tmp_path"]
    bus_events: list[tuple[str, dict[str, Any]]] = isolated_web_env["bus_events"]
    monkeypatch.setattr(ai_chat_store, "history_path", lambda: str(tmp_path / "ai_chat_history.json"))
    ai_route._LAST_APPLIED_ACTION.clear()

    proposal = {
        "proposal_id": "prop_watch_1",
        "kind": "watchlist",
        "items": [
            {"type_id": 34, "name": "三钛合金", "region_id": 10000002, "note": "AI监控"},
            {"type_id": 35, "name": "类银超金属", "region_id": 10000002, "note": "AI监控2"},
        ],
    }

    r1 = client.post("/api/ai/proposals/apply", json={"proposal": proposal, "indices": [0, 1]})
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["ok"] is True
    assert d1["kind"] == "watchlist"
    assert len(d1["ids"]) == 2
    assert any(evt == "watchlist_changed" for evt, _ in bus_events)

    # 幂等防重复
    r2 = client.post("/api/ai/proposals/apply", json={"proposal": proposal, "indices": [0, 1]})
    assert r2.status_code == 200
    assert r2.json()["ok"] is False
    assert r2.json()["error_code"] == "already_applied"

    # 撤销
    u = client.post("/api/ai/proposals/undo")
    assert u.status_code == 200
    assert u.json()["ok"] is True
    assert u.json()["removed"] == 2

    # Multibuy
    mb = client.post(
        "/api/ai/proposals/multibuy",
        json={"items": [{"name": "Tritanium", "quantity": 1000}, {"name": "Pyerite", "quantity": 500}]},
    )
    assert mb.status_code == 200
    assert "Tritanium" in mb.json()["text"]
    assert "1000" in mb.json()["text"]


def test_ai_image_guard_strip_compact_export_models_and_test(
    isolated_web_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = isolated_web_env["client"]
    tmp_path: Path = isolated_web_env["tmp_path"]
    hist_file = tmp_path / "ai_chat_history.json"
    monkeypatch.setattr(ai_chat_store, "history_path", lambda: str(hist_file))

    # 不支持图片时返回 400
    _configure_fake_ai(monkeypatch, supports_image=False)
    tiny_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\n1234").decode("ascii")
    bad_img = client.post(
        "/api/ai/chat",
        json={"message": "看图", "image_data_url": f"data:image/png;base64,{tiny_b64}"},
    )
    assert bad_img.status_code == 400

    # 支持图片时落盘历史绝不含 base64 data URL
    _configure_fake_ai(monkeypatch, supports_image=True)

    def _simple_stream(self: Any, messages: list[dict[str, Any]], **kwargs: Any) -> ai_client.AiResponse:
        return ai_client.AiResponse(
            content="收到图片分析完毕。",
            reasoning="",
            tool_calls=[],
            usage=ai_client.AiUsage(prompt_tokens=50, completion_tokens=10),
        )

    monkeypatch.setattr(ai_client.AiClient, "chat_stream", _simple_stream)
    ok_img = client.post(
        "/api/ai/chat",
        json={"message": "看图", "image_data_url": f"data:image/png;base64,{tiny_b64}"},
    )
    assert ok_img.status_code == 200
    raw_hist = hist_file.read_text(encoding="utf-8")
    assert "data:image/png;base64," not in raw_hist

    # 取消端点可调用
    cancel_resp = client.post("/api/ai/chat/cancel", json={"request_id": "req_missing"})
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["ok"] is True

    # 测试连接调用 test_connection()
    monkeypatch.setattr(ai_client.AiClient, "test_connection", lambda self: (True, "连通正常"))
    t_resp = client.post("/api/ai/test", json={})
    assert t_resp.status_code == 200
    assert t_resp.json() == {"ok": True, "message": "连通正常"}

    # 获取模型持久化 context_windows
    monkeypatch.setattr(
        ai_client.AiClient,
        "list_models_with_meta",
        lambda self: (["gpt-4o", "gpt-4o-mini"], {"gpt-4o": 128000}),
    )
    m_resp = client.post("/api/ai/models", json={})
    assert m_resp.status_code == 200
    assert "gpt-4o" in m_resp.json()["models"]
    assert m_resp.json()["context_windows"]["gpt-4o"] == 128000

    # 会话压缩与导出
    sid = ai_chat_store.active_session_id()
    for i in range(8):
        ai_chat_store.append_message({"role": "user" if i % 2 == 0 else "assistant", "content": f"历史消息 {i} " * 20})
    c_resp = client.post(f"/api/ai/sessions/{sid}/compact")
    assert c_resp.status_code == 200
    assert c_resp.json()["ok"] is True
    assert c_resp.json()["after_tokens"] <= c_resp.json()["before_tokens"]

    e_resp = client.get(f"/api/ai/sessions/{sid}/export")
    assert e_resp.status_code == 200
    assert e_resp.json()["ok"] is True
    assert e_resp.json()["markdown"]


def test_ai_regenerate_truncates_previous_turn(
    isolated_web_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = isolated_web_env["client"]
    tmp_path: Path = isolated_web_env["tmp_path"]
    monkeypatch.setattr(ai_chat_store, "history_path", lambda: str(tmp_path / "ai_chat_history.json"))
    _configure_fake_ai(monkeypatch)

    seq = {"n": 0}

    def _stream(self: Any, messages: list[dict[str, Any]], **kwargs: Any) -> ai_client.AiResponse:
        seq["n"] += 1
        return ai_client.AiResponse(
            content=f"回复第{seq['n']}版",
            reasoning="",
            tool_calls=[],
            usage=ai_client.AiUsage(prompt_tokens=20, completion_tokens=5),
        )

    monkeypatch.setattr(ai_client.AiClient, "chat_stream", _stream)
    client.post("/api/ai/chat", json={"message": "你好"})
    client.post("/api/ai/chat", json={"message": "", "regenerate": True})

    msgs = ai_chat_store.load_messages()
    user_msgs = [m for m in msgs if m.get("role") == "user"]
    asst_msgs = [m for m in msgs if m.get("role") == "assistant"]
    assert len(user_msgs) == 1
    assert len(asst_msgs) == 1
    assert "第2版" in asst_msgs[0]["content"]


def test_characters_schema_market_calc_and_guard_last(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    schema = client.get("/api/system/characters/schema")
    assert schema.status_code == 200
    s_data = schema.json()
    assert len(s_data["skill_categories"]) >= 5
    assert len(s_data["ore_specializations"]) >= 20
    assert len(s_data["implant_slots"]) == 3
    assert len(s_data["trade_hubs"]) >= 4

    calc = client.post(
        "/api/system/characters/calc-market",
        json={
            "skills": {"会计学": 5, "经纪人关系": 5},
            "standings": {"Jita": {"faction_standing": 5.0, "corp_standing": 5.0}},
        },
    )
    assert calc.status_code == 200
    c_data = calc.json()
    assert c_data["sales_tax"] < 7.5
    assert c_data["hubs"][0]["broker_fee"] < 3.0

    # 禁止删空最后 1 个角色
    bad = client.put("/api/system/characters", json={"data": {"current": "", "characters": {}}})
    assert bad.status_code == 400


def test_hangars_patch_rig_catalog_references_and_repoint_delete(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    h1 = client.post("/api/system/hangars", json={"name": "旧机库", "system_id": 30000142}).json()["id"]
    h2 = client.post("/api/system/hangars", json={"name": "新机库", "system_id": 30002187}).json()["id"]

    cat = client.get("/api/system/hangars/rig-catalog?facility_type=raitaru")
    assert cat.status_code == 200
    assert len(cat.json()["facilities"]) >= 3

    patch_resp = client.patch(
        f"/api/system/hangars/{h1}",
        json={
            "name": "重命名工业库",
            "solar_system_id": 30002187,
            "facility_type": "raitaru",
            "facility_tax": 0.5,
            "rigs": [],
        },
    )
    assert patch_resp.status_code == 200, patch_resp.text
    assert patch_resp.json()["hangar"]["name"] == "重命名工业库"
    assert patch_resp.json()["hangar"]["facility_tax"] == pytest.approx(0.5)

    # 给 h1 挂一条默认机库与一条计划引用
    client.put("/api/system/hangars/defaults", json={"mat": h1})
    db = isolated_web_env["db"]
    with db.write_transaction("user") as conn:
        conn.execute(
            "INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (?, 34, 100, 4.0)",
            (h1,),
        )
        conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, mat_hangar_id, deposit_hangar_id, status) "
            "VALUES (587, '裂谷级', ?, ?, 'pending')",
            (h1, h1),
        )

    refs = client.get(f"/api/system/hangars/{h1}/references")
    assert refs.status_code == 200
    assert refs.json()["detail"]["inventory_count"] == 1
    assert refs.json()["detail"]["mat_plan_count"] == 1
    assert "mat" in refs.json()["detail"]["default_keys"]

    # 改指到 h2 后安全删除 h1（默认机库与计划引用均改指到 h2）
    del_resp = client.delete(f"/api/system/hangars/{h1}?repoint_to={h2}")
    assert del_resp.status_code == 200, del_resp.text
    from services.infra import user_settings

    assert user_settings.load_settings().get("default_mat_hangar_id") == h2
    plan_row = db.query_one(
        "user", "SELECT mat_hangar_id, deposit_hangar_id FROM production_plans WHERE product_type_id = 587"
    )
    assert plan_row is not None and int(plan_row["mat_hangar_id"]) == h2 and int(plan_row["deposit_hangar_id"]) == h2


def test_startup_checks_and_init_status(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    sc = client.get("/api/system/startup-checks")
    assert sc.status_code == 200
    sc_data = sc.json()
    assert sc_data["progress"] == 100
    assert len(sc_data["steps"]) >= 5

    init_st = client.get("/api/system/init/status?probe_esi=false")
    assert init_st.status_code == 200
    steps = init_st.json()["steps"]
    assert len(steps) >= 8
    assert all("key" in s and "done" in s and "label" in s for s in steps)


def test_system_settings_close_action(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    default_resp = client.get("/api/system/settings")
    assert default_resp.status_code == 200
    assert default_resp.json()["close_action"] == "ask"

    for action in ("tray", "exit", "ask"):
        patch_resp = client.patch("/api/system/settings", json={"close_action": action})
        assert patch_resp.status_code == 200
        assert patch_resp.json()["close_action"] == action
        assert client.get("/api/system/settings").json()["close_action"] == action

    client.patch("/api/system/settings", json={"close_action": "tray"})
    for bad in ("invalid", 123, "", None):
        bad_resp = client.patch("/api/system/settings", json={"close_action": bad})
        assert bad_resp.status_code == 200
        assert bad_resp.json()["close_action"] == "tray"
