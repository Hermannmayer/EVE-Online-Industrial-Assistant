"""Anthropic Messages 与 Ollama Native 协议的流式传输。"""

from __future__ import annotations

import http.client
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from .base import _AiClientBase
from .errors import _cancelled_error, _sanitize_error_detail
from .models import AiClientError, AiResponse, AiUsage, _decode_tool_calls, _ThinkStreamSplitter
from .parsing import _int_or_zero
from .transport import _build_opener

_MAX_STREAM_BYTES = 16 * 1024 * 1024


def _stream_error(prefix: str, detail: Any) -> AiClientError:
    clean = _sanitize_error_detail(str(detail))
    return AiClientError(f"{prefix}：{clean}" if clean else prefix)


class _NativeStreamMixin(_AiClientBase):
    """解析 Anthropic Messages 与 Ollama Native 的流式响应。"""

    def _post_stream_anthropic(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: float,
        *,
        on_delta: Callable[[str, str], Any] | None,
        cancel_event: threading.Event | None,
    ) -> AiResponse:
        pinned_ips = self._validate_urls(url)
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        opener = _build_opener(allow_lan=bool(self._config.allow_lan), pinned_ips=pinned_ips)
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_by_idx: dict[int, dict[str, Any]] = {}
        usage = AiUsage()
        model = ""
        finish_reason = ""
        emitted_any = False

        try:
            response = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            error = _stream_error("连不上模型服务", exc)
            error.retryable = True  # type: ignore[attr-defined]
            raise error from exc

        try:
            total_bytes = 0
            for raw_line in response:
                if cancel_event is not None and cancel_event.is_set():
                    response.close()
                    err = _cancelled_error()
                    err.partial_response = AiResponse(  # type: ignore[attr-defined]
                        content="".join(content_parts),
                        reasoning="".join(reasoning_parts),
                        tool_calls=[tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx)],
                        usage=usage,
                        model=model,
                        finish_reason=finish_reason,
                    )
                    raise err
                total_bytes += len(raw_line)
                if total_bytes > _MAX_STREAM_BYTES:
                    err = _stream_error("流式响应超过大小上限", f"{total_bytes} > {_MAX_STREAM_BYTES} bytes")
                    err.retryable = False  # type: ignore[attr-defined]
                    raise err
                line = raw_line.decode("utf-8", "replace").rstrip("\r\n")
                if not line.startswith("data:"):
                    continue
                payload_str = line[5:].lstrip()
                if not payload_str:
                    continue
                try:
                    ev = json.loads(payload_str)
                except json.JSONDecodeError:
                    continue
                if not isinstance(ev, dict):
                    continue
                ev_type = str(ev.get("type") or "")
                if ev_type == "message_start":
                    msg_obj = ev.get("message") or {}
                    if isinstance(msg_obj, dict):
                        model = str(msg_obj.get("model") or model)
                        u = msg_obj.get("usage") or {}
                        if isinstance(u, dict):
                            usage.prompt_tokens = _int_or_zero(u.get("input_tokens"))
                            usage.cached_tokens = _int_or_zero(u.get("cache_read_input_tokens"))
                elif ev_type == "content_block_start":
                    idx = _int_or_zero(ev.get("index"))
                    blk = ev.get("content_block") or {}
                    if isinstance(blk, dict) and blk.get("type") == "tool_use":
                        tool_calls_by_idx[idx] = {
                            "id": str(blk.get("id") or ""),
                            "type": "function",
                            "function": {"name": str(blk.get("name") or ""), "arguments": ""},
                        }
                elif ev_type == "content_block_delta":
                    idx = _int_or_zero(ev.get("index"))
                    delta = ev.get("delta") or {}
                    if not isinstance(delta, dict):
                        continue
                    dtype = delta.get("type")
                    if dtype == "text_delta":
                        piece = str(delta.get("text") or "")
                        if piece:
                            content_parts.append(piece)
                            if on_delta is not None:
                                emitted_any = True
                                on_delta("content", piece)
                    elif dtype == "thinking_delta":
                        piece = str(delta.get("thinking") or "")
                        if piece:
                            reasoning_parts.append(piece)
                            if on_delta is not None:
                                emitted_any = True
                                on_delta("reasoning", piece)
                    elif dtype == "input_json_delta" and idx in tool_calls_by_idx:
                        tool_calls_by_idx[idx]["function"]["arguments"] += str(delta.get("partial_json") or "")
                elif ev_type == "message_delta":
                    delta = ev.get("delta") or {}
                    if isinstance(delta, dict) and delta.get("stop_reason"):
                        finish_reason = str(delta["stop_reason"])
                    u = ev.get("usage") or {}
                    if isinstance(u, dict) and u.get("output_tokens") is not None:
                        usage.completion_tokens = _int_or_zero(u.get("output_tokens"))
                elif ev_type == "error":
                    err_obj = ev.get("error") or {}
                    msg = err_obj.get("message") if isinstance(err_obj, dict) else err_obj
                    err = _stream_error("模型报错", msg)
                    err.retryable = False  # type: ignore[attr-defined]
                    raise err
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            if cancel_event is not None and cancel_event.is_set():
                err = _cancelled_error()
                err.partial_response = AiResponse(  # type: ignore[attr-defined]
                    content="".join(content_parts),
                    reasoning="".join(reasoning_parts),
                    tool_calls=[tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx)],
                    usage=usage,
                    model=model,
                    finish_reason=finish_reason,
                )
                raise err from exc
            err = _stream_error("流式传输中断", exc)
            err.retryable = not emitted_any  # type: ignore[attr-defined]
            raise err from exc
        finally:
            response.close()

        return AiResponse(
            content="".join(content_parts),
            reasoning="".join(reasoning_parts),
            tool_calls=_decode_tool_calls([tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx)]),
            usage=usage,
            model=model,
            finish_reason=finish_reason,
        )

    def _post_stream_ollama(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: float,
        *,
        on_delta: Callable[[str, str], Any] | None,
        cancel_event: threading.Event | None,
    ) -> AiResponse:
        pinned_ips = self._validate_urls(url)
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        opener = _build_opener(allow_lan=bool(self._config.allow_lan), pinned_ips=pinned_ips)
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_acc: list[dict[str, Any]] = []
        usage = AiUsage()
        model = ""
        finish_reason = ""
        emitted_any = False
        think_splitter = _ThinkStreamSplitter()

        try:
            response = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            error = _stream_error("连不上本地 Ollama 服务", exc)
            error.retryable = True  # type: ignore[attr-defined]
            raise error from exc

        try:
            total_bytes = 0
            for raw_line in response:
                if cancel_event is not None and cancel_event.is_set():
                    response.close()
                    for k, piece in think_splitter.flush():
                        if k == "reasoning":
                            reasoning_parts.append(piece)
                        else:
                            content_parts.append(piece)
                    err = _cancelled_error()
                    err.partial_response = AiResponse(  # type: ignore[attr-defined]
                        content="".join(content_parts),
                        reasoning="".join(reasoning_parts),
                        tool_calls=list(tool_calls_acc),
                        usage=usage,
                        model=model,
                        finish_reason=finish_reason,
                    )
                    raise err
                total_bytes += len(raw_line)
                if total_bytes > _MAX_STREAM_BYTES:
                    err = _stream_error("本地流式响应超过大小上限", f"{total_bytes} > {_MAX_STREAM_BYTES} bytes")
                    err.retryable = False  # type: ignore[attr-defined]
                    raise err
                line = raw_line.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(chunk, dict):
                    continue
                if chunk.get("model"):
                    model = str(chunk["model"])
                msg = chunk.get("message") or {}
                if isinstance(msg, dict):
                    r_piece = msg.get("thinking") or ""
                    if r_piece:
                        reasoning_parts.append(str(r_piece))
                        if on_delta is not None:
                            emitted_any = True
                            on_delta("reasoning", str(r_piece))
                    c_piece = msg.get("content") or ""
                    if c_piece:
                        for k, p in think_splitter.feed(str(c_piece)):
                            if k == "reasoning":
                                reasoning_parts.append(p)
                            else:
                                content_parts.append(p)
                            if on_delta is not None:
                                emitted_any = True
                                on_delta(k, p)
                    raw_tcs = msg.get("tool_calls") or []
                    for tc in raw_tcs:
                        if not isinstance(tc, dict):
                            continue
                        fn = tc.get("function") or {}
                        if not isinstance(fn, dict) or not fn.get("name"):
                            continue
                        raw_args = fn.get("arguments")
                        args_str = (
                            raw_args if isinstance(raw_args, str) else json.dumps(raw_args or {}, ensure_ascii=False)
                        )
                        tool_calls_acc.append(
                            {
                                "id": str(tc.get("id") or f"ollama_call_{len(tool_calls_acc)}"),
                                "type": "function",
                                "function": {
                                    "name": str(fn.get("name") or ""),
                                    "arguments": args_str,
                                },
                            }
                        )
                if chunk.get("done"):
                    finish_reason = str(chunk.get("done_reason") or "stop")
                    usage = AiUsage(
                        prompt_tokens=_int_or_zero(chunk.get("prompt_eval_count")),
                        completion_tokens=_int_or_zero(chunk.get("eval_count")),
                    )
                    break
            for k, p in think_splitter.flush():
                if k == "reasoning":
                    reasoning_parts.append(p)
                else:
                    content_parts.append(p)
                if on_delta is not None:
                    on_delta(k, p)
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            for k, piece in think_splitter.flush():
                if k == "reasoning":
                    reasoning_parts.append(piece)
                else:
                    content_parts.append(piece)
            if cancel_event is not None and cancel_event.is_set():
                err = _cancelled_error()
                err.partial_response = AiResponse(  # type: ignore[attr-defined]
                    content="".join(content_parts),
                    reasoning="".join(reasoning_parts),
                    tool_calls=list(tool_calls_acc),
                    usage=usage,
                    model=model,
                    finish_reason=finish_reason,
                )
                raise err from exc
            err = _stream_error("本地流式传输中断", exc)
            err.retryable = not emitted_any  # type: ignore[attr-defined]
            raise err from exc
        finally:
            response.close()

        return AiResponse(
            content="".join(content_parts),
            reasoning="".join(reasoning_parts),
            tool_calls=_decode_tool_calls(tool_calls_acc),
            usage=usage,
            model=model,
            finish_reason=finish_reason,
        )
