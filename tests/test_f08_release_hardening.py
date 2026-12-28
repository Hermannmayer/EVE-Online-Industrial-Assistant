"""F08 发布加固回归：ESI 刷新锁取消泄漏、AI 会话串写与流取消、MCP HTTP SSRF、退出关库顺序。"""

from __future__ import annotations

import asyncio
import http.server
import json
import socket
import threading
import time
import urllib.error
from collections.abc import Generator
from typing import Any, cast

import pytest


def test_esi_refresh_lock_cancel_does_not_leak() -> None:
    """等待刷新锁的协程被取消后，后台线程即使随后拿到锁也必须释放，不得永久占锁。"""
    from services.esi import esi_oauth_service

    lock = threading.Lock()
    assert lock.acquire(blocking=False)

    async def _scenario() -> None:
        waiter = asyncio.create_task(esi_oauth_service._acquire_refresh_lock(lock))
        await asyncio.sleep(0.05)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        lock.release()
        await asyncio.sleep(0.2)
        assert not lock.locked(), "被取消的等待者把刷新锁永久泄漏在后台线程里"
        assert lock.acquire(blocking=False)
        lock.release()

    asyncio.run(_scenario())


def test_esi_refresh_lock_acquires_and_isolates_per_character(monkeypatch: pytest.MonkeyPatch) -> None:
    """无竞争时直接持锁返回，且不同 character_id 使用互不相同的锁。"""
    from services.esi import esi_oauth_service

    monkeypatch.setattr(esi_oauth_service, "_REFRESH_LOCKS", {})
    lock_a = esi_oauth_service._get_refresh_lock(900001)
    lock_b = esi_oauth_service._get_refresh_lock(900002)
    assert lock_a is esi_oauth_service._get_refresh_lock(900001)
    assert lock_a is not lock_b

    async def _scenario() -> None:
        await esi_oauth_service._acquire_refresh_lock(lock_a)
        assert lock_a.locked()
        lock_a.release()
        assert not lock_a.locked()

    asyncio.run(_scenario())


def test_ai_chat_store_explicit_session_append_does_not_cross_write() -> None:
    """显式 session_id 追加只写目标会话；目标不存在时丢弃，不落到当前活跃会话。"""
    from services.ai import ai_chat_store

    ai_chat_store.clear()
    session_a = ai_chat_store.active_session_id()
    session_b = ai_chat_store.create_session("会话 B")["id"]
    ai_chat_store.append_message({"role": "user", "text": "只写 A"}, session_id=session_a)
    assert [m["text"] for m in ai_chat_store.load_messages(session_a)] == ["只写 A"]
    assert ai_chat_store.load_messages(session_b) == []
    assert ai_chat_store.active_session_id() == session_b

    ai_chat_store.append_message({"role": "assistant", "text": "目标会话已删除"}, session_id="missing-session")
    assert ai_chat_store.load_messages(session_b) == []
    assert [m["text"] for m in ai_chat_store.load_messages(session_a)] == ["只写 A"]


def test_ai_chat_stream_writes_back_to_target_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """流式对话期间切换活跃会话，助手消息仍必须写回请求指定的目标会话。"""
    from api.routes.ai import chat as chat_route
    from services.ai import ai_chat_store, ai_client, ai_settings

    cfg = ai_settings.AiConfig(
        provider="openai",
        base_url="https://example.invalid/v1",
        api_key="sk-test",
        model="gpt-4o",
        fast_model="gpt-4o-mini",
        protocol="openai",
        context_window=32768,
    )
    monkeypatch.setattr(chat_route, "is_configured", lambda: True)
    monkeypatch.setattr(chat_route, "load_ai_config", lambda: cfg)
    monkeypatch.setattr(chat_route, "tool_schemas", lambda include_mcp=True, include_actions=True: [])
    monkeypatch.setattr(chat_route, "build_system_prompt", lambda mode, extra="": "system")

    ai_chat_store.clear()
    session_a = ai_chat_store.active_session_id()
    session_b = ai_chat_store.create_session("会话 B")["id"]

    def _fake_chat_stream(self: Any, messages: list[dict[str, Any]], **kwargs: Any) -> ai_client.AiResponse:
        ai_chat_store.switch_session(session_b)
        return ai_client.AiResponse(content="回复只属于 A", usage=ai_client.AiUsage())

    monkeypatch.setattr(ai_client.AiClient, "chat_stream", _fake_chat_stream)

    response = chat_route.chat_stream({"message": "问题 A", "session_id": session_a})

    async def _collect() -> list[Any]:
        return [chunk async for chunk in response.body_iterator]

    events = asyncio.run(_collect())
    assert any("回复只属于 A" in str(event) for event in events)
    assert ai_chat_store.active_session_id() == session_b
    messages_a = ai_chat_store.load_messages(session_a)
    assert [m["role"] for m in messages_a] == ["user", "assistant"]
    assert messages_a[-1]["content"] == "回复只属于 A"
    assert ai_chat_store.load_messages(session_b) == []


def test_ai_stream_round_cancel_returns_without_waiting_for_blocked_upstream() -> None:
    """取消后增量队列不再无限阻塞，及时产出 _round_done，不等待卡住的上游线程。"""
    from api.routes.ai._common import _run_chat_stream_round
    from services.ai import ai_client

    cancel_event = threading.Event()
    release = threading.Event()
    started = threading.Event()

    class _BlockedClient:
        def chat_stream(self, messages: list[dict[str, Any]], **kwargs: Any) -> ai_client.AiResponse:
            started.set()
            release.wait(5.0)
            return ai_client.AiResponse(content="迟到的回复")

    events: list[dict[str, Any]] = []

    def _consume() -> None:
        events.extend(
            _run_chat_stream_round(
                blocked,
                [{"role": "user", "content": "hi"}],
                tools=None,
                cancel_event=cancel_event,
            )
        )

    blocked: Any = _BlockedClient()
    consumer = threading.Thread(target=_consume)
    consumer.start()
    assert started.wait(2.0)
    time.sleep(0.05)
    begin = time.monotonic()
    cancel_event.set()
    consumer.join(timeout=1.5)
    elapsed = time.monotonic() - begin
    release.set()
    assert not consumer.is_alive(), "取消后仍在等待被阻塞的上游线程"
    assert elapsed < 1.0
    assert events and events[-1].get("_round_done") is True


def test_ai_stream_round_close_sets_cancel_event_for_upstream() -> None:
    """消费者提前关闭生成器时置位取消事件，让客户端关闭上游响应流。"""
    from api.routes.ai._common import _run_chat_stream_round
    from services.ai import ai_client

    cancel_event = threading.Event()
    release = threading.Event()

    class _StreamingClient:
        def chat_stream(self, messages: list[dict[str, Any]], **kwargs: Any) -> ai_client.AiResponse:
            kwargs["on_delta"]("content", "部分输出")
            release.wait(5.0)
            return ai_client.AiResponse(content="部分输出")

    stream: Any = _StreamingClient()
    generator = cast(
        Generator[dict[str, Any], None, None],
        _run_chat_stream_round(
            stream,
            [{"role": "user", "content": "hi"}],
            tools=None,
            cancel_event=cancel_event,
        ),
    )
    first = next(generator)
    assert first.get("content") == "部分输出"
    assert not cancel_event.is_set()
    try:
        generator.close()
        assert cancel_event.is_set(), "消费者提前关闭时未通知上游客户端取消（响应流不会关闭）"
    finally:
        release.set()


def _start_http_server(
    handler: type[http.server.BaseHTTPRequestHandler],
) -> http.server.ThreadingHTTPServer:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_mcp_http_blocks_cross_origin_redirect_to_internal_target() -> None:
    """MCP HTTP 客户端不得跟随跨域 3xx 跳转到内网/元数据地址。"""
    from services.ai import ai_mcp

    hits: list[str] = []

    class _InternalHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            hits.append(self.path)
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"tools": []}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    internal = _start_http_server(_InternalHandler)
    internal_port = int(internal.server_address[1])

    class _RedirectHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{internal_port}/latest/meta-data/")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            return

    redirector = _start_http_server(_RedirectHandler)
    redirect_port = int(redirector.server_address[1])
    try:
        server = ai_mcp.McpServerConfig(
            name="redirect",
            transport="http",
            url=f"http://127.0.0.1:{redirect_port}/mcp",
        )
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            ai_mcp._rpc_http(server, "tools/list", {})
        assert "跨域重定向" in str(excinfo.value)
        assert hits == [], "MCP HTTP 客户端跟随了跨域重定向并访问了内网目标"
    finally:
        redirector.shutdown()
        redirector.server_close()
        internal.shutdown()
        internal.server_close()


def test_mcp_http_blocks_dns_rebinding_to_link_local(monkeypatch: pytest.MonkeyPatch) -> None:
    """域名解析到云元数据链路本地地址时，MCP HTTP 请求必须在发出前拒绝。"""
    from services.ai import ai_mcp, ai_settings

    def _fake_getaddrinfo(*args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]

    monkeypatch.setattr(ai_settings.socket, "getaddrinfo", _fake_getaddrinfo)
    server = ai_mcp.McpServerConfig(name="rebind", transport="http", url="https://rebind.example/mcp")
    with pytest.raises(ValueError, match="链路本地"):
        ai_mcp._rpc_http(server, "tools/list", {})


def test_cleanup_runtime_cancels_ai_streams_jobs_and_scheduler_before_closing_db(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """退出收尾必须先取消活跃 AI 流/运行中后台任务并停调度器，再关闭 SQLite 与 DuckDB。"""
    import api.jobs as jobs_module
    import api.scheduler as scheduler_module
    import services.infra.database_manager as db_module
    import services.storage.history_parquet_store as parquet_module
    from api import server
    from api.routes.ai import _common as ai_common

    order: list[str] = []

    class _RecordingEvent:
        def set(self) -> None:
            order.append("cancel_ai_stream")

    class _FakeJobManager:
        def list_recent(self, limit: int = 30) -> list[dict[str, Any]]:
            return [
                {"id": "job-running", "status": "running"},
                {"id": "job-done", "status": "completed"},
            ]

        def cancel(self, job_id: str) -> bool:
            order.append(f"cancel_job:{job_id}")
            return True

        def shutdown(self, wait: bool = False, cancel_futures: bool = False) -> None:
            assert wait is True and cancel_futures is True
            order.append("shutdown_jobs")

    class _FakeScheduler:
        def stop(self, timeout: float = 0.0) -> None:
            assert timeout == 3.0
            order.append("stop_scheduler")

    class _FakeDb:
        def checkpoint_all(self, mode: str = "PASSIVE") -> None:
            assert mode == "TRUNCATE"
            order.append("checkpoint_all")

        def close_all(self) -> None:
            order.append("close_sqlite")

    monkeypatch.setattr(ai_common, "_ACTIVE_CANCELS", {"req-1": _RecordingEvent()})
    monkeypatch.setattr(jobs_module, "get_job_manager", lambda: _FakeJobManager())
    monkeypatch.setattr(scheduler_module, "get_scheduler", lambda: _FakeScheduler())
    monkeypatch.setattr(db_module, "get_db", lambda: _FakeDb())
    monkeypatch.setattr(parquet_module, "release_idle_duckdb", lambda force=False: order.append("close_duckdb"))

    server._cleanup_runtime()

    assert order == [
        "cancel_ai_stream",
        "stop_scheduler",
        "shutdown_jobs",
        "checkpoint_all",
        "close_sqlite",
        "close_duckdb",
    ]
