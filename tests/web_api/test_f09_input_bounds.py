"""F09 回归：非法请求体不产生 500、查询 limit 与 type_id/me/te/discount 边界、传输层错误脱敏。"""

from __future__ import annotations

import urllib.error
from typing import Any

import pytest

from services.ai.ai_client import AiClient, AiClientError
from services.ai.ai_settings import AiConfig


def test_market_estimate_rejects_malformed_payload(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    for payload in (
        {"items": "bad"},
        {"items": [{"type_id": "abc"}]},
        {"items": [{"type_id": 34, "quantity": "abc"}]},
        {"items": [], "discount": "abc"},
    ):
        resp = client.post("/api/market/estimate", json=payload)
        assert resp.status_code == 400, f"{payload} -> {resp.status_code} {resp.text}"

    ok = client.post("/api/market/estimate", json={"items": [{"type_id": 34, "quantity": 2}], "discount": 1.0})
    assert ok.status_code == 200, ok.text


def test_market_estimate_discount_bounds(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    bad_values: tuple[Any, ...] = (
        0,
        0.0,
        -1,
        0.001,
        10.01,
        "abc",
        "",
        "nan",
        "inf",
        True,
        [],
        {},
    )
    for bad in bad_values:
        resp = client.post("/api/market/estimate", json={"items": [], "discount": bad})
        assert resp.status_code == 400, f"discount={bad!r} -> {resp.status_code} {resp.text}"

    for raw in (
        '{"items": [], "discount": NaN}',
        '{"items": [], "discount": Infinity}',
        '{"items": [], "discount": -Infinity}',
    ):
        resp = client.post("/api/market/estimate", content=raw, headers={"Content-Type": "application/json"})
        assert resp.status_code == 400, f"{raw} -> {resp.status_code} {resp.text}"

    bodies: list[dict[str, Any]] = [{"items": []}, {"items": [], "discount": None}]
    for body in bodies:
        resp = client.post("/api/market/estimate", json=body)
        assert resp.status_code == 200, resp.text
        assert resp.json()["discount"] == 1.0

    for good in (0.01, 0.5, 1.0, 10.0):
        resp = client.post("/api/market/estimate", json={"items": [], "discount": good})
        assert resp.status_code == 200, resp.text
        assert resp.json()["discount"] == good


def test_wallet_preview_rejects_invalid_hangar_id(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    for payload in (
        {"hangar_id": "abc", "text": "Tritanium\t10\t5.0"},
        {"hangar_id": {"nested": True}, "text": "Tritanium\t10\t5.0"},
        {"hangar_id": [1], "text": "Tritanium\t10\t5.0"},
    ):
        resp = client.post("/api/inventory/import/wallet-preview", json=payload)
        assert resp.status_code == 400, f"{payload} -> {resp.status_code} {resp.text}"


@pytest.mark.parametrize(
    ("path", "bad_limits"),
    [
        ("/api/query/suggest?q=Tritanium&limit={}", ("0", "-1", "2001")),
        ("/api/query/all-items?limit={}", ("0", "-1", "2001")),
        ("/api/query/manufacturable?limit={}", ("0", "-1", "2001")),
        ("/api/system/search/systems?q=Jita&limit={}", ("0", "-1", "2001")),
        ("/api/system/search/items?q=Tritanium&limit={}", ("0", "-1", "2001")),
        ("/api/system/jobs?limit={}", ("0", "-1", "2001")),
    ],
)
def test_query_limit_bounds(isolated_web_env: dict[str, Any], path: str, bad_limits: tuple[str, ...]) -> None:
    client = isolated_web_env["client"]
    for bad in bad_limits:
        resp = client.get(path.format(bad))
        assert resp.status_code == 422, f"{path.format(bad)} -> {resp.status_code} {resp.text}"
    ok = client.get(path.format("1"))
    assert ok.status_code == 200, ok.text
    body = ok.json()
    rows = body if isinstance(body, list) else (body.get("items") or body.get("jobs") or body.get("results") or [])
    assert isinstance(rows, list)
    assert len(rows) <= 1


def test_manufacturable_post_limit_bounds(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    for bad in (0, 2001):
        resp = client.post("/api/query/manufacturable", json={"limit": bad, "score_params": {"hub": "Jita"}})
        assert resp.status_code == 422, f"limit={bad} -> {resp.status_code} {resp.text}"


@pytest.mark.parametrize(
    "path",
    [
        "/api/query/item/0",
        "/api/query/item/-1",
        "/api/query/item/0/orders",
        "/api/query/item/0/refine",
        "/api/query/item/0/materials",
        "/api/query/item/0/advice",
        "/api/market/history/0",
    ],
)
def test_type_id_path_bounds(isolated_web_env: dict[str, Any], path: str) -> None:
    resp = isolated_web_env["client"].get(path)
    assert resp.status_code == 422, f"{path} -> {resp.status_code} {resp.text}"


def test_compare_type_id_me_te_bounds(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    for payload in (
        {"items": [{"type_id": 0}], "mode": "trade"},
        {"items": [34], "mode": "manufacturing", "me": 11},
        {"items": [34], "mode": "manufacturing", "te": 21},
    ):
        resp = client.post("/api/query/compare", json=payload)
        assert resp.status_code == 422, f"{payload} -> {resp.status_code} {resp.text}"


def test_transport_connection_error_is_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    from services.ai.ai_client import transport as ai_transport

    client = AiClient(AiConfig(base_url="https://api.example.com/v1", api_key="sk-test"))
    monkeypatch.setattr(client, "_validate_urls", lambda _url: None)

    class _FailingOpener:
        def open(self, request: Any, timeout: float = 0.0) -> Any:
            raise urllib.error.URLError("upstream failed sk-ant-api03-abcdef1234567890")

    monkeypatch.setattr(ai_transport, "_build_opener", lambda **_kwargs: _FailingOpener())
    with pytest.raises(AiClientError) as excinfo:
        client._request("POST", "https://api.example.com/v1/chat/completions", b"{}", {}, 5.0)
    message = str(excinfo.value)
    assert "sk-ant-" not in message
    assert "连不上模型服务" in message


_STREAM_METHODS = ("_post_stream", "_post_stream_responses", "_post_stream_anthropic", "_post_stream_ollama")


@pytest.mark.parametrize("method_name", _STREAM_METHODS)
def test_streaming_connection_error_is_sanitized(monkeypatch: pytest.MonkeyPatch, method_name: str) -> None:
    from services.ai.ai_client import streaming_native, streaming_openai

    client = AiClient(AiConfig(base_url="https://api.example.com/v1", api_key="sk-test"))
    monkeypatch.setattr(client, "_validate_urls", lambda _url: None)

    class _FailingOpener:
        def open(self, request: Any, timeout: float = 0.0) -> Any:
            raise urllib.error.URLError("upstream failed sk-ant-api03-abcdef1234567890")

    for module in (streaming_openai, streaming_native):
        monkeypatch.setattr(module, "_build_opener", lambda **_kwargs: _FailingOpener())

    with pytest.raises(AiClientError) as excinfo:
        getattr(client, method_name)(
            "https://api.example.com/v1/stream", b"{}", {}, 5.0, on_delta=None, cancel_event=None
        )
    message = str(excinfo.value)
    assert "sk-ant-" not in message
    assert message


@pytest.mark.parametrize("method_name", _STREAM_METHODS)
def test_streaming_interrupted_error_is_sanitized(monkeypatch: pytest.MonkeyPatch, method_name: str) -> None:
    from services.ai.ai_client import streaming_native, streaming_openai

    client = AiClient(AiConfig(base_url="https://api.example.com/v1", api_key="sk-test"))
    monkeypatch.setattr(client, "_validate_urls", lambda _url: None)

    class _BrokenResponse:
        def __iter__(self) -> Any:
            raise urllib.error.URLError("stream broke sk-ant-api03-abcdef1234567890")

        def close(self) -> None:
            return None

    class _Opener:
        def open(self, request: Any, timeout: float = 0.0) -> Any:
            return _BrokenResponse()

    for module in (streaming_openai, streaming_native):
        monkeypatch.setattr(module, "_build_opener", lambda **_kwargs: _Opener())

    with pytest.raises(AiClientError) as excinfo:
        getattr(client, method_name)(
            "https://api.example.com/v1/stream", b"{}", {}, 5.0, on_delta=None, cancel_event=None
        )
    message = str(excinfo.value)
    assert "sk-ant-" not in message
    assert message


def test_streaming_upstream_error_chunk_is_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    from services.ai.ai_client import streaming_openai

    client = AiClient(AiConfig(base_url="https://api.example.com/v1", api_key="sk-test"))
    monkeypatch.setattr(client, "_validate_urls", lambda _url: None)

    class _ErrorResponse:
        def __iter__(self) -> Any:
            yield b'data: {"error":{"message":"bad key sk-ant-api03-abcdef1234567890"}}\n'

        def close(self) -> None:
            return None

    class _Opener:
        def open(self, request: Any, timeout: float = 0.0) -> Any:
            return _ErrorResponse()

    monkeypatch.setattr(streaming_openai, "_build_opener", lambda **_kwargs: _Opener())
    with pytest.raises(AiClientError) as excinfo:
        client._post_stream(
            "https://api.example.com/v1/chat/completions", b"{}", {}, 5.0, on_delta=None, cancel_event=None
        )
    message = str(excinfo.value)
    assert "sk-ant-" not in message
    assert "[REDACTED]" in message
