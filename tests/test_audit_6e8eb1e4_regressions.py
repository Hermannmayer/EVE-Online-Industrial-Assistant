"""6e8eb1e4 全量审计（P0/P1/P2）核心回归测试。"""

from __future__ import annotations

import asyncio
import socket
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import HTTPException

from api.routes.query._orders_helpers import _is_fresh_market_time
from api.routes.query.prices import open_market_in_game_route
from domain.contract_analysis import STATUS_NO_PRICE, STATUS_PARTIAL_PRICE
from domain.contract_arbitrage import evaluate_contract_arbitrage
from domain.scoring import calc_reaction_score
from services.ai import ai_mcp, ai_settings
from services.ai.ai_client.transport import _PinnedHTTPConnection
from services.industry.plan_metrics import SubitemCost, calculate_personal_margin


def test_p0_verify_resolved_host_fails_closed_on_invalid_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    def _bad_dns(*args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("not-an-ip", 443))]

    monkeypatch.setattr(ai_settings.socket, "getaddrinfo", _bad_dns)
    with pytest.raises(ValueError, match="非法 IP"):
        ai_settings.verify_resolved_host("https://api.example.com/v1", allow_lan=False)


def test_p0_pinned_http_connection_uses_verified_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    called_targets: list[tuple[str, int]] = []

    class _DummySock:
        pass

    def _fake_create_conn(addr: tuple[str, int], timeout: Any = None, source_address: Any = None) -> Any:
        called_targets.append(addr)
        return _DummySock()

    monkeypatch.setattr(socket, "create_connection", _fake_create_conn)
    conn = _PinnedHTTPConnection("api.example.com", 80, pinned_ips={("api.example.com", 80): ["93.184.216.34"]})
    conn.connect()
    assert called_targets == [("93.184.216.34", 80)]
    assert conn.host == "api.example.com"


def test_p2_validate_base_url_allows_lan_hostname_and_blocks_public_http(monkeypatch: pytest.MonkeyPatch) -> None:
    assert ai_settings.validate_base_url("http://ollama.lan:11434/v1", allow_lan=True) == "http://ollama.lan:11434/v1"

    monkeypatch.setattr(
        ai_settings.socket,
        "getaddrinfo",
        lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.50", 11434))],
    )
    assert ai_settings.verify_resolved_host("http://ollama.lan:11434/v1", allow_lan=True) == ["192.168.1.50"]

    monkeypatch.setattr(
        ai_settings.socket,
        "getaddrinfo",
        lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 11434))],
    )
    with pytest.raises(ValueError, match="https://"):
        ai_settings.verify_resolved_host("http://ollama.lan:11434/v1", allow_lan=True)


def test_p2_redact_url_for_log_strips_secrets() -> None:
    redacted = ai_settings._redact_url_for_log("https://user:secret@example.com:8443/v1?api_key=sk-123#frag")
    assert "secret" not in redacted
    assert "sk-123" not in redacted
    assert "frag" not in redacted
    assert redacted == "https://example.com:8443/v1"


def test_p1_mcp_stdio_handshake_and_dotted_server_name() -> None:
    script = (
        "import json, sys\n"
        "line1 = json.loads(sys.stdin.readline())\n"
        "assert line1['method'] == 'initialize'\n"
        "print(json.dumps({'jsonrpc': '2.0', 'id': 1, 'result': {'protocolVersion': '2024-11-05'}}), flush=True)\n"
        "line2 = json.loads(sys.stdin.readline())\n"
        "assert line2['method'] == 'notifications/initialized'\n"
        "line3 = json.loads(sys.stdin.readline())\n"
        "print(json.dumps({'jsonrpc': '2.0', 'id': line3['id'], 'result': {'content': 'ok'}}), flush=True)\n"
    )
    srv = ai_mcp.McpServerConfig(name="my.corp.mcp", transport="stdio", command=(sys.executable, "-c", script))
    res = ai_mcp._rpc_stdio(srv, "tools/call", {"name": "ping", "arguments": {}})
    assert res == {"content": "ok"}

    matched, sname, tname = ai_mcp._resolve_mcp_server_and_tool("mcp.my.corp.mcp.ping.v2", [srv])
    assert matched is srv
    assert sname == "my.corp.mcp"
    assert tname == "ping.v2"


def test_p1_market_orders_live_inside_running_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    from services.ai.tools import market_tools

    async def _fake_live(tid: int, rid: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        return ([{"price": 100.0}], [{"price": 110.0}])

    from services.market import live_orders_service

    monkeypatch.setattr(live_orders_service, "fetch_live_orders_async", _fake_live)

    class _FakeDB:
        def query_all(self, *args: Any, **kwargs: Any) -> list[Any]:
            return []

        def connect(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("skip user db")

    monkeypatch.setattr(market_tools, "_h_market_price", lambda *a, **kw: [])
    monkeypatch.setattr(market_tools, "get_db", lambda: _FakeDB())

    async def _invoke() -> dict[str, Any]:
        return market_tools._h_market_orders_live({"type_id": 34, "fetch_live": True})

    out = asyncio.run(_invoke())
    assert out["source"] == "esi_live"
    assert out["buy_orders"] == [{"price": 100.0}]
    assert out["sell_orders"] == [{"price": 110.0}]


def test_p1_calculate_personal_margin_covered_qty_none_not_multiplied() -> None:
    result = {
        "materials": [{"type_id": 100, "qty": 5, "total_qty": 50, "unit_price": 10.0}],
        "revenue_per_run": 100.0,
        "fees_per_run": 0.0,
        "margin": 0.0,
    }
    # covered_qty=None 时 unit_cost=400.0 表示整行总成本，不是单价（不该乘以 need=50 变成 20000）
    margin = calculate_personal_margin(
        result,
        inv_map={},
        runs=10,
        parallels=1,
        cost_overrides={100: SubitemCost(unit_cost=400.0, covered_qty=None)},
    )
    assert margin == pytest.approx(150.0, abs=0.01)


def test_p1_calc_reaction_score_preserves_highsec_status_and_finite() -> None:
    class _FakePrices:
        def get_price(self, type_id: int, price_type: str, hub: str | None = None) -> float | None:
            return 1000.0 if type_id == 200 else 10.0

        def get_adjusted_price(self, type_id: int) -> float | None:
            return float("nan")

        def get_system_cost_index(
            self, system_id: int | None, activity: str = "manufacturing", hub: str = "Jita"
        ) -> float:
            return float("nan")

        def get_volume(self, type_id: int, vol_type: str = "total", hub: str | None = None) -> int:
            return 10000

    res = calc_reaction_score(
        product_type_id=200,
        prod_qty=10,
        prod_price=1000.0,
        materials=((100, "Mat", 1),),
        base_time=3600,
        prices=_FakePrices(),
        char_config=None,
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        system_id=30000142,
        system_security=0.9,
    )
    assert res["status"] == "高安禁止反应"
    assert res["profit_per_run"] > 0


def test_p1_contract_arbitrage_unpriced_bpc_and_ask_missing() -> None:
    recipe_map = {1001: {"product_type_id": 2001, "product_qty": 1, "materials": [(3001, 10)]}}
    res_bpc = evaluate_contract_arbitrage(
        contract={"price": 100.0, "type": "item_exchange"},
        items=[{"type_id": 1001, "quantity": 1, "is_included": True, "is_blueprint_copy": True, "runs": 1}],
        buy_price_map={2001: 5000.0},
        sell_price_map={2001: 5000.0},
        recipes=recipe_map,
        blueprint_type_ids={1001},
    )
    assert STATUS_NO_PRICE in res_bpc["risk_flags"]
    assert res_bpc["arbitrage_safe"] is False

    res_ask = evaluate_contract_arbitrage(
        contract={"price": 100.0, "type": "item_exchange"},
        items=[
            {"type_id": 500, "quantity": 1, "is_included": True},
            {"type_id": 999, "quantity": 1, "is_included": False},
        ],
        buy_price_map={500: 1000.0},
        sell_price_map={500: 1200.0},
    )
    assert res_ask["buyer_ask_missing"] == 1
    assert STATUS_PARTIAL_PRICE in res_ask["risk_flags"]


def test_p2_orders_freshness_utc_and_open_market_rejects_bool() -> None:
    now_utc = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)
    assert _is_fresh_market_time((now_utc - timedelta(days=1)).isoformat(), now=now_utc) is True
    assert _is_fresh_market_time((now_utc - timedelta(days=10)).isoformat(), now=now_utc) is False

    with pytest.raises(HTTPException) as exc:
        open_market_in_game_route({"type_id": True})
    assert exc.value.status_code == 400
