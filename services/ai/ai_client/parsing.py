"""AI 客户端非流式响应解析与用量字段解析。"""

from __future__ import annotations

import json
from typing import Any

from .base import _AiClientBase
from .models import AiClientError, AiResponse, AiUsage, _decode_tool_calls, _split_inline_think


def _int_or_zero(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _parse_usage_openai(u: Any) -> AiUsage:
    if not isinstance(u, dict):
        return AiUsage()
    prompt_details = u.get("prompt_tokens_details") or {}
    completion_details = u.get("completion_tokens_details") or {}
    cached = _int_or_zero(prompt_details.get("cached_tokens")) if isinstance(prompt_details, dict) else 0
    if not cached:
        cached = _int_or_zero(u.get("prompt_cache_hit_tokens"))
    reasoning = _int_or_zero(completion_details.get("reasoning_tokens")) if isinstance(completion_details, dict) else 0
    return AiUsage(
        prompt_tokens=_int_or_zero(u.get("prompt_tokens")),
        completion_tokens=_int_or_zero(u.get("completion_tokens")),
        cached_tokens=cached,
        reasoning_tokens=reasoning,
    )


class _ParsingMixin(_AiClientBase):
    """解析各协议的非流式响应。"""

    def _parse(self, raw: bytes) -> AiResponse:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AiClientError("模型返回的不是 JSON，可能 Base URL 填错了") from exc
        if not isinstance(data, dict):
            raise AiClientError("模型返回结构异常")
        if "error" in data and data["error"]:
            message = data["error"]
            if isinstance(message, dict):
                message = message.get("message") or message
            raise AiClientError(f"模型报错：{message}")

        choices = data.get("choices") or []
        if not choices:
            raise AiClientError("模型没有返回任何结果")
        first = choices[0] if isinstance(choices[0], dict) else {}
        message = first.get("message") or {}
        raw_content = str(message.get("content") or "")
        reasoning = str(message.get("reasoning_content") or message.get("reasoning") or "")
        if not reasoning and "<think>" in raw_content:
            reasoning, raw_content = _split_inline_think(raw_content)

        return AiResponse(
            content=raw_content,
            reasoning=reasoning,
            tool_calls=_decode_tool_calls(list(message.get("tool_calls") or [])),
            usage=_parse_usage_openai(data.get("usage")),
            model=str(data.get("model") or ""),
            finish_reason=str(first.get("finish_reason") or ""),
        )

    def _parse_responses(self, raw: bytes) -> AiResponse:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AiClientError("模型返回的不是 JSON，可能 Base URL 填错了") from exc
        if not isinstance(data, dict):
            raise AiClientError("模型返回结构异常")
        if data.get("error"):
            err_obj = data["error"]
            msg = err_obj.get("message") if isinstance(err_obj, dict) else err_obj
            raise AiClientError(f"模型报错：{msg}")

        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for item in data.get("output") or []:
            if not isinstance(item, dict):
                continue
            itype = item.get("type")
            if itype == "message":
                for blk in item.get("content") or []:
                    if isinstance(blk, dict) and blk.get("type") in ("output_text", "text"):
                        content_parts.append(str(blk.get("text") or ""))
            elif itype == "reasoning":
                for blk in item.get("summary") or []:
                    if isinstance(blk, dict) and blk.get("text"):
                        reasoning_parts.append(str(blk["text"]))
            elif itype == "function_call":
                tool_calls.append(
                    {
                        "id": str(item.get("call_id") or item.get("id") or ""),
                        "type": "function",
                        "function": {
                            "name": str(item.get("name") or ""),
                            "arguments": str(item.get("arguments") or "{}"),
                        },
                    }
                )
        u = data.get("usage") or {}
        in_det = u.get("input_tokens_details") or {} if isinstance(u, dict) else {}
        out_det = u.get("output_tokens_details") or {} if isinstance(u, dict) else {}
        usage = AiUsage(
            prompt_tokens=_int_or_zero(u.get("input_tokens")) if isinstance(u, dict) else 0,
            completion_tokens=_int_or_zero(u.get("output_tokens")) if isinstance(u, dict) else 0,
            cached_tokens=_int_or_zero(in_det.get("cached_tokens")) if isinstance(in_det, dict) else 0,
            reasoning_tokens=_int_or_zero(out_det.get("reasoning_tokens")) if isinstance(out_det, dict) else 0,
        )
        return AiResponse(
            content="".join(content_parts),
            reasoning="".join(reasoning_parts),
            tool_calls=_decode_tool_calls(tool_calls),
            usage=usage,
            model=str(data.get("model") or ""),
            finish_reason=str(data.get("status") or ""),
        )

    def _parse_anthropic(self, raw: bytes) -> AiResponse:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AiClientError("模型返回的不是 JSON，可能 Base URL 填错了") from exc
        if not isinstance(data, dict):
            raise AiClientError("模型返回结构异常")
        if data.get("type") == "error" or data.get("error"):
            err_obj = data.get("error") or {}
            msg = err_obj.get("message") if isinstance(err_obj, dict) else err_obj
            raise AiClientError(f"模型报错：{msg}")

        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for blk in data.get("content") or []:
            if not isinstance(blk, dict):
                continue
            btype = blk.get("type")
            if btype == "text":
                content_parts.append(str(blk.get("text") or ""))
            elif btype == "thinking":
                reasoning_parts.append(str(blk.get("thinking") or ""))
            elif btype == "tool_use":
                tool_calls.append(
                    {
                        "id": str(blk.get("id") or ""),
                        "type": "function",
                        "function": {
                            "name": str(blk.get("name") or ""),
                            "arguments": json.dumps(blk.get("input") or {}, ensure_ascii=False),
                        },
                    }
                )
        u = data.get("usage") or {}
        usage = AiUsage(
            prompt_tokens=_int_or_zero(u.get("input_tokens")) if isinstance(u, dict) else 0,
            completion_tokens=_int_or_zero(u.get("output_tokens")) if isinstance(u, dict) else 0,
            cached_tokens=_int_or_zero(u.get("cache_read_input_tokens")) if isinstance(u, dict) else 0,
        )
        return AiResponse(
            content="".join(content_parts),
            reasoning="".join(reasoning_parts),
            tool_calls=_decode_tool_calls(tool_calls),
            usage=usage,
            model=str(data.get("model") or ""),
            finish_reason=str(data.get("stop_reason") or ""),
        )

    def _parse_ollama(self, raw: bytes) -> AiResponse:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AiClientError("本地 Ollama 返回的不是 JSON") from exc
        if not isinstance(data, dict):
            raise AiClientError("本地 Ollama 返回结构异常")
        if data.get("error"):
            raise AiClientError(f"Ollama 报错：{data['error']}")
        msg = data.get("message") or {}
        raw_content = str(msg.get("content") or "")
        reasoning = str(msg.get("thinking") or "")
        if not reasoning and "<think>" in raw_content:
            reasoning, raw_content = _split_inline_think(raw_content)
        raw_tcs = msg.get("tool_calls") or []
        ollama_tcs: list[dict[str, Any]] = []
        for idx, tc in enumerate(raw_tcs):
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            if not isinstance(fn, dict) or not fn.get("name"):
                continue
            raw_args = fn.get("arguments")
            args_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args or {}, ensure_ascii=False)
            ollama_tcs.append(
                {
                    "id": str(tc.get("id") or f"ollama_call_{idx}"),
                    "type": "function",
                    "function": {
                        "name": str(fn.get("name") or ""),
                        "arguments": args_str,
                    },
                }
            )
        return AiResponse(
            content=raw_content,
            reasoning=reasoning,
            tool_calls=_decode_tool_calls(ollama_tcs),
            usage=AiUsage(
                prompt_tokens=_int_or_zero(data.get("prompt_eval_count")),
                completion_tokens=_int_or_zero(data.get("eval_count")),
            ),
            model=str(data.get("model") or ""),
            finish_reason=str(data.get("done_reason") or "stop"),
        )
