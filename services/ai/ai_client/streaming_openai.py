"""OpenAI Chat 与 Responses 协议的流式传输。"""

from __future__ import annotations

import http.client
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from core.logger import log

from .base import _AiClientBase
from .errors import _cancelled_error, _sanitize_error_detail
from .models import AiClientError, AiResponse, AiUsage, _decode_tool_calls, _ThinkStreamSplitter
from .parsing import _int_or_zero, _parse_usage_openai
from .transport import _build_opener

_MAX_STREAM_BYTES = 16 * 1024 * 1024


def _stream_error(prefix: str, detail: Any) -> AiClientError:
    clean = _sanitize_error_detail(str(detail))
    return AiClientError(f"{prefix}：{clean}" if clean else prefix)


class _OpenAIStreamMixin(_AiClientBase):
    """解析 OpenAI Chat 与 Responses 的流式响应。"""

    def _post_stream(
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
        last_tc_idx = -1
        usage = AiUsage()
        model = ""
        finish_reason = ""
        think_splitter = _ThinkStreamSplitter()

        try:
            response = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            error = _stream_error("连不上模型服务", exc)
            error.retryable = True  # type: ignore[attr-defined]
            raise error from exc

        emitted_any = False

        def _emit(kind: str, piece: str) -> None:
            nonlocal emitted_any
            if not piece:
                return
            if kind == "reasoning":
                reasoning_parts.append(piece)
            else:
                content_parts.append(piece)
            if on_delta is not None:
                emitted_any = True
                on_delta(kind, piece)

        try:
            total_bytes = 0
            for raw_line in response:
                if cancel_event is not None and cancel_event.is_set():
                    response.close()
                    for k, p in think_splitter.flush():
                        _emit(k, p)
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
                if not line or line.startswith(":") or not line.startswith("data:"):
                    continue
                payload_str = line[5:].lstrip()
                if not payload_str:
                    continue
                if payload_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload_str)
                except json.JSONDecodeError:
                    log.debug("忽略非标准 OpenAI SSE 行: %r", payload_str[:160])
                    continue
                if not isinstance(chunk, dict):
                    continue
                if chunk.get("error"):
                    err_obj = chunk["error"]
                    msg = err_obj.get("message") or err_obj if isinstance(err_obj, dict) else err_obj
                    err = _stream_error("模型报错", msg)
                    err.retryable = False  # type: ignore[attr-defined]
                    raise err
                if chunk.get("model"):
                    model = str(chunk["model"])
                if isinstance(chunk.get("usage"), dict):
                    usage = _parse_usage_openai(chunk["usage"])
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                first = choices[0] if isinstance(choices[0], dict) else {}
                if first.get("finish_reason"):
                    finish_reason = str(first["finish_reason"])
                delta = first.get("delta") or {}
                if not isinstance(delta, dict):
                    continue
                r_piece = delta.get("reasoning_content") or delta.get("reasoning")
                if r_piece:
                    _emit("reasoning", str(r_piece))
                c_piece = delta.get("content")
                if c_piece:
                    for k, p in think_splitter.feed(str(c_piece)):
                        _emit(k, p)
                for tc in delta.get("tool_calls") or []:
                    if not isinstance(tc, dict):
                        continue
                    raw_idx = tc.get("index")
                    if raw_idx is None:
                        tc_id = str(tc.get("id") or "")
                        if last_tc_idx < 0:
                            idx = 0
                        elif tc_id and tool_calls_by_idx.get(last_tc_idx, {}).get("id") not in ("", tc_id):
                            idx = last_tc_idx + 1
                        else:
                            idx = last_tc_idx
                    else:
                        idx = _int_or_zero(raw_idx)
                    last_tc_idx = max(last_tc_idx, idx)
                    entry = tool_calls_by_idx.setdefault(
                        idx,
                        {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                    )
                    if tc.get("id"):
                        entry["id"] = str(tc["id"])
                    if tc.get("type"):
                        entry["type"] = str(tc["type"])
                    fn = tc.get("function") or {}
                    if isinstance(fn, dict):
                        if fn.get("name"):
                            entry["function"]["name"] += str(fn["name"])
                        if fn.get("arguments") is not None:
                            entry["function"]["arguments"] += str(fn["arguments"])
            for k, p in think_splitter.flush():
                _emit(k, p)
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            for k, p in think_splitter.flush():
                _emit(k, p)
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

    def _post_stream_responses(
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
        tool_calls_by_item: dict[str, dict[str, Any]] = {}
        tool_order: list[str] = []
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
                        tool_calls=[tool_calls_by_item[k] for k in tool_order],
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
                if not payload_str or payload_str == "[DONE]":
                    continue
                try:
                    ev = json.loads(payload_str)
                except json.JSONDecodeError:
                    log.debug("忽略非标准 Responses SSE 行: %r", payload_str[:160])
                    continue
                if not isinstance(ev, dict):
                    continue
                ev_type = str(ev.get("type") or "")
                if ev_type == "response.output_text.delta":
                    piece = str(ev.get("delta") or "")
                    if piece:
                        content_parts.append(piece)
                        if on_delta is not None:
                            emitted_any = True
                            on_delta("content", piece)
                elif ev_type in ("response.reasoning_summary_text.delta", "response.reasoning.delta"):
                    piece = str(ev.get("delta") or "")
                    if piece:
                        reasoning_parts.append(piece)
                        if on_delta is not None:
                            emitted_any = True
                            on_delta("reasoning", piece)
                elif ev_type == "response.output_item.added":
                    item = ev.get("item") or {}
                    if isinstance(item, dict) and item.get("type") == "function_call":
                        item_id = str(item.get("id") or item.get("call_id") or f"call_{len(tool_order)}")
                        if item_id not in tool_calls_by_item:
                            tool_order.append(item_id)
                        tool_calls_by_item[item_id] = {
                            "id": str(item.get("call_id") or item_id),
                            "type": "function",
                            "function": {
                                "name": str(item.get("name") or ""),
                                "arguments": str(item.get("arguments") or ""),
                            },
                        }
                elif ev_type == "response.function_call_arguments.delta":
                    item_id = str(ev.get("item_id") or "")
                    if item_id in tool_calls_by_item:
                        tool_calls_by_item[item_id]["function"]["arguments"] += str(ev.get("delta") or "")
                elif ev_type == "response.completed":
                    resp_obj = ev.get("response") or {}
                    if isinstance(resp_obj, dict):
                        model = str(resp_obj.get("model") or model)
                        finish_reason = str(resp_obj.get("status") or "completed")
                        u = resp_obj.get("usage") or {}
                        if isinstance(u, dict):
                            in_det = u.get("input_tokens_details") or {}
                            out_det = u.get("output_tokens_details") or {}
                            usage = AiUsage(
                                prompt_tokens=_int_or_zero(u.get("input_tokens")),
                                completion_tokens=_int_or_zero(u.get("output_tokens")),
                                cached_tokens=_int_or_zero(in_det.get("cached_tokens"))
                                if isinstance(in_det, dict)
                                else 0,
                                reasoning_tokens=_int_or_zero(out_det.get("reasoning_tokens"))
                                if isinstance(out_det, dict)
                                else 0,
                            )
                elif ev_type == "error":
                    msg = (ev.get("error") or {}).get("message") if isinstance(ev.get("error"), dict) else ev
                    err = _stream_error("模型报错", msg)
                    err.retryable = False  # type: ignore[attr-defined]
                    raise err
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            if cancel_event is not None and cancel_event.is_set():
                err = _cancelled_error()
                err.partial_response = AiResponse(  # type: ignore[attr-defined]
                    content="".join(content_parts),
                    reasoning="".join(reasoning_parts),
                    tool_calls=[tool_calls_by_item[k] for k in tool_order],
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
            tool_calls=_decode_tool_calls([tool_calls_by_item[k] for k in tool_order]),
            usage=usage,
            model=model,
            finish_reason=finish_reason,
        )
