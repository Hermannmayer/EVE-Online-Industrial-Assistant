"""Phase 3 AI 底层引擎、只读工具扩展与提案真实化回归测试。"""

from __future__ import annotations

import http.server
import json
import threading
import time
import uuid
from datetime import date, timedelta
from typing import Any

import pytest

from services import ai_proposals, ai_settings, ai_tools, user_settings
from services.ai_client import AiClient, AiClientError, is_reasoning_model

pytestmark = pytest.mark.fast


def _start_server(handler_cls: type[http.server.BaseHTTPRequestHandler]) -> tuple[http.server.ThreadingHTTPServer, int]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, int(server.server_address[1])


def test_is_reasoning_model_detection() -> None:
    for name in ("deepseek-r1", "deepseek/deepseek-r1:free", "deepseek-reasoner", "o1", "o1-mini", "o3-mini", "o4-mini", "qwq-32b"):
        assert is_reasoning_model(name) is True, name
    for name in ("", "gpt-4o", "deepseek-chat", "claude-3-5-sonnet"):
        assert is_reasoning_model(name) is False, name


def test_reasoning_model_skips_temperature_and_test_connection() -> None:
    captured: list[dict[str, Any]] = []

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            captured.append(body)
            resp = {
                "model": body["model"],
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "pong", "reasoning_content": "thinking..."},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 7},
            }
            raw = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: object) -> None:
            return

    server, port = _start_server(_Handler)
    try:
        r_client = AiClient(ai_settings.AiConfig(base_url=f"http://127.0.0.1:{port}/v1", api_key="sk-test", model="deepseek-r1"))
        ok, msg = r_client.test_connection()
        assert ok is True
        assert "deepseek-r1" in msg
        assert "temperature" not in captured[0]

        res = r_client.chat([{"role": "user", "content": "hi"}])
        assert res.reasoning == "thinking..."
        assert res.content == "pong"

        n_client = AiClient(ai_settings.AiConfig(base_url=f"http://127.0.0.1:{port}/v1", api_key="sk-test", model="gpt-4o"))
        n_client.chat([{"role": "user", "content": "hi"}])
        assert "temperature" in captured[2]
    finally:
        server.shutdown()
        server.server_close()


def test_chat_stream_sse_deltas_and_tool_calls() -> None:
    sse_events = [
        {"model": "deepseek-r1", "choices": [{"delta": {"reasoning_content": "先想一下"}}]},
        {"choices": [{"delta": {"reasoning_content": "再查工具"}}]},
        {"choices": [{"delta": {"content": "好的，"}}]},
        {"choices": [{"delta": {"content": "这就查。"}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": {"name": "item.search", "arguments": '{"query":'}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"三钛"}'}}]}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 12, "completion_tokens": 8}},
    ]

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(length).decode("utf-8"))
            assert req["stream"] is True
            assert "temperature" not in req
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for ev in sse_events:
                self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode())
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        def log_message(self, format: str, *args: object) -> None:
            return

    server, port = _start_server(_Handler)
    try:
        client = AiClient(ai_settings.AiConfig(base_url=f"http://127.0.0.1:{port}/v1", api_key="sk-test", model="deepseek-r1"))
        deltas: list[tuple[str, str]] = []
        resp = client.chat_stream(
            [{"role": "user", "content": "查三钛"}],
            on_delta=lambda kind, text: deltas.append((kind, text)),
        )
        assert deltas == [
            ("reasoning", "先想一下"),
            ("reasoning", "再查工具"),
            ("content", "好的，"),
            ("content", "这就查。"),
        ]
        assert resp.reasoning == "先想一下再查工具"
        assert resp.content == "好的，这就查。"
        assert resp.finish_reason == "tool_calls"
        assert resp.usage.total == 20
        assert len(resp.tool_calls) == 1
        assert resp.tool_calls[0]["function"]["name"] == "item.search"
        assert json.loads(resp.tool_calls[0]["function"]["arguments"]) == {"query": "三钛"}
    finally:
        server.shutdown()
        server.server_close()


def test_chat_stream_cancel_event_aborts() -> None:
    cancel = threading.Event()

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            _ = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for i in range(10):
                ev = {"choices": [{"delta": {"content": f"chunk-{i}"}}]}
                try:
                    self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode())
                    self.wfile.flush()
                except OSError:
                    break
                time.sleep(0.05)

        def log_message(self, format: str, *args: object) -> None:
            return

    server, port = _start_server(_Handler)
    try:
        client = AiClient(ai_settings.AiConfig(base_url=f"http://127.0.0.1:{port}/v1", api_key="sk-test", model="gpt-4o"))

        def _on_delta(_kind: str, _text: str) -> None:
            cancel.set()

        with pytest.raises(AiClientError, match="已取消"):
            client.chat_stream([{"role": "user", "content": "hi"}], on_delta=_on_delta, cancel_event=cancel)
    finally:
        server.shutdown()
        server.server_close()


def test_http_429_retry_after_and_5xx_backoff() -> None:
    state = {"calls": 0}

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            _ = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            state["calls"] += 1
            if state["calls"] == 1:
                self.send_response(429)
                self.send_header("Retry-After", "0")
                self.end_headers()
                self.wfile.write(b"rate limited")
                return
            if state["calls"] == 2:
                self.send_response(503)
                self.send_header("Retry-After", "0")
                self.end_headers()
                self.wfile.write(b"busy")
                return
            raw = json.dumps({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: object) -> None:
            return

    server, port = _start_server(_Handler)
    try:
        client = AiClient(ai_settings.AiConfig(base_url=f"http://127.0.0.1:{port}/v1", api_key="sk-test", model="gpt-4o"))
        resp = client.chat([{"role": "user", "content": "hi"}])
        assert resp.content == "ok"
        assert state["calls"] == 3
    finally:
        server.shutdown()
        server.server_close()


def _seed_tool_dbs(db_manager: Any) -> None:
    with db_manager.connect("ref") as conn:
        conn.execute(
            """CREATE TABLE item (
                type_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT,
                group_id INTEGER, en_group_name TEXT, zh_group_name TEXT,
                market_group_id INTEGER, en_market_group_name TEXT, zh_market_group_name TEXT,
                volume REAL, iconID INTEGER, meta_group_id INTEGER, category_id INTEGER
            )"""
        )
        conn.executemany(
            "INSERT INTO item (type_id, en_name, zh_name, zh_group_name, zh_market_group_name) VALUES (?, ?, ?, ?, ?)",
            [
                (34, "Tritanium", "三钛合金", "矿物", "基础矿物"),
                (587, "Rifter", "裂谷级", "护卫舰", "米玛塔尔护卫舰"),
            ],
        )
    with db_manager.connect("bp") as conn:
        conn.execute(
            """CREATE TABLE blueprint_products (
                blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER,
                quantity INTEGER DEFAULT 1, probability REAL DEFAULT 1.0,
                PRIMARY KEY (blueprint_type_id, activity, product_type_id)
            )"""
        )
        conn.execute(
            "INSERT INTO blueprint_products (blueprint_type_id, activity, product_type_id) VALUES (787, 'manufacturing', 587)"
        )
    with db_manager.connect("user") as conn:
        conn.execute(
            """CREATE TABLE hangars (
                id INTEGER PRIMARY KEY, name TEXT, notes TEXT,
                solar_system_id INTEGER, facility_type TEXT, facility_tax REAL, rigs TEXT
            )"""
        )
        conn.execute("INSERT INTO hangars (id, name, notes, solar_system_id) VALUES (1, '主仓库', '吉他', 30000142)")
        conn.execute(
            """CREATE TABLE open_orders (
                order_id INTEGER PRIMARY KEY, is_buy INTEGER, price REAL, volume_total INTEGER,
                volume_remain INTEGER, location_id INTEGER, location_name TEXT, type_id INTEGER,
                type_name TEXT, issued TEXT, duration INTEGER, char_id INTEGER, is_corp INTEGER, imported_at TEXT
            )"""
        )
        conn.executemany(
            "INSERT INTO open_orders (order_id, is_buy, price, volume_total, volume_remain, type_id, type_name) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(101, 1, 5.1, 1000, 500, 34, "三钛合金"), (102, 0, 500000.0, 2, 1, 587, "裂谷级")],
        )
        conn.execute(
            """CREATE TABLE watchlist_items (
                id INTEGER PRIMARY KEY, type_id INTEGER, region_id INTEGER, note TEXT,
                price_threshold_buy REAL, price_threshold_sell REAL,
                last_buy_price REAL, last_sell_price REAL,
                created_at TEXT, updated_at TEXT, added_price REAL
            )"""
        )
        conn.execute(
            "INSERT INTO watchlist_items (id, type_id, region_id, note, added_price) VALUES (1, 34, 10000002, '关注', 5.0)"
        )
        conn.execute(
            """CREATE TABLE production_plans (
                id INTEGER PRIMARY KEY, type_id INTEGER, product_name TEXT,
                char_name TEXT, status TEXT, parallels INTEGER DEFAULT 1,
                activity TEXT DEFAULT 'manufacturing', data_json TEXT DEFAULT '{}',
                created_at TEXT DEFAULT ''
            )"""
        )
        conn.execute(
            "INSERT INTO production_plans (id, type_id, product_name, char_name, status, parallels, activity) VALUES (1, 587, '裂谷级', '', 'running', 2, 'manufacturing')"
        )
        conn.execute(
            """CREATE TABLE user_blueprints (
                id INTEGER PRIMARY KEY, hangar_id INTEGER, blueprint_type_id INTEGER, is_bpo INTEGER,
                me_level INTEGER, te_level INTEGER, runs INTEGER, quantity INTEGER, notes TEXT, cost_per_run REAL
            )"""
        )
        conn.execute(
            "INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity) VALUES (1, 1, 787, 1, 10, 20, 0, 1)"
        )
    with db_manager.connect("mkt") as conn:
        conn.execute(
            "CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL, buy_volume INTEGER, sell_volume INTEGER, fetch_time TEXT)"
        )
        conn.execute(
            "INSERT INTO market_prices VALUES (34, 10000002, 5.0, 5.5, 100, 200, '2026-12-11T12:00:00')"
        )
        conn.execute(
            "CREATE TABLE price_history (type_id INTEGER, region_id INTEGER, date TEXT, average REAL, volume INTEGER, order_count INTEGER)"
        )
        today = date.today()
        for offset in range(6):
            day = (today - timedelta(days=offset)).isoformat()
            price = 12.0 if offset < 3 else 6.0
            conn.execute("INSERT INTO price_history VALUES (34, 10000002, ?, ?, 1000, 10)", (day, price))


def test_item_search_and_new_readonly_tools(db_manager: Any) -> None:
    _seed_tool_dbs(db_manager)

    assert "item.search" in ai_tools.SYSTEM_PROMPT

    res_zh = ai_tools.call("item.search", {"query": "裂谷"})
    assert res_zh["ok"] is True
    assert res_zh["data"][0]["type_id"] == 587
    assert res_zh["data"][0]["blueprint_type_id"] == 787

    res_en = ai_tools.call("item.search", {"query": "tritanium"})
    assert res_en["ok"] is True
    assert res_en["data"][0]["type_id"] == 34
    assert res_en["data"][0]["blueprint_type_id"] is None

    hangars = ai_tools.call("inventory.hangars", {})
    assert hangars["ok"] is True
    assert hangars["data"][0]["name"] == "主仓库"

    cap = ai_tools.call("character.capacity", {})
    assert cap["ok"] is True
    assert isinstance(cap["data"], list)

    orders = ai_tools.call("orders.open", {"is_buy": True})
    assert orders["ok"] is True
    assert len(orders["data"]) == 1
    assert orders["data"][0]["order_id"] == 101

    wl = ai_tools.call("watchlist.list", {})
    assert wl["ok"] is True
    assert wl["data"][0]["type_id"] == 34

    movers = ai_tools.call("market.movers", {"days": 3, "limit": 10})
    assert movers["ok"] is True
    assert movers["data"][0]["typeId"] == 34
    assert movers["data"][0]["chg"] == pytest.approx(100.0)


def test_truncate_tool_result_preserves_valid_json_and_omitted_rows() -> None:
    envelope = {
        "ok": True,
        "data": [{"type_id": i, "name": f"物品-{i}-" + ("x" * 60)} for i in range(50)],
        "meta": {"tool": "item.search", "rows": 50, "truncated": False, "source": "ref.item", "as_of": None},
    }
    text = ai_tools.truncate_tool_result(envelope, max_chars=800)
    assert len(text) <= 800
    parsed = json.loads(text)
    assert parsed["meta"]["truncated"] is True
    assert parsed["meta"]["omitted_rows"] == 50 - len(parsed["data"])
    assert len(parsed["data"]) > 0

    tiny = ai_tools.truncate_tool_result({"ok": True, "data": {"items": [{"a": "x" * 500}]}, "meta": {"truncated": False}}, max_chars=180)
    parsed_tiny = json.loads(tiny)
    assert parsed_tiny["meta"]["truncated"] is True


def test_proposals_uuid_owned_blueprint_me_te_hubs_and_multibuy(db_manager: Any, isolate_user_settings: Any) -> None:
    _seed_tool_dbs(db_manager)
    user_settings.save_settings({"price_settings": {"mat_hub": "Amarr", "prod_hub": "Dodixie"}})

    prop = ai_proposals.build_proposal(
        [
            {"product_type_id": 587, "product_name": "裂谷级", "blueprint_type_id": 787, "runs": 3, "material_count": 5, "missing": []},
            {"product_type_id": 999, "product_name": "未知船", "blueprint_type_id": 9999, "runs": 1, "material_count": 2, "missing": []},
        ],
        hangar_id=1,
    )
    uuid.UUID(prop["proposal_id"])

    rows = ai_proposals.plan_rows(prop, [0, 1])
    assert len(rows) == 2
    assert rows[0]["data"]["me"] == 10
    assert rows[0]["data"]["te"] == 20
    assert rows[0]["mat_hub"] == "Amarr"
    assert rows[0]["sell_hub"] == "Dodixie"
    assert rows[1]["data"]["me"] == 0
    assert rows[1]["data"]["te"] == 0

    purchase = ai_proposals.build_purchase_proposal(
        "裂谷级",
        [{"type_id": 34, "name": "三钛合金", "short": 1200, "subtotal": 6000.0}],
        hangar_id=1,
    )
    uuid.UUID(purchase["proposal_id"])
    assert ai_proposals.format_purchase_multibuy(purchase["items"]) == "三钛合金 1200"
