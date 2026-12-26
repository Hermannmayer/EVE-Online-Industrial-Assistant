"""各 AI 协议请求 payload 的构造。"""

from __future__ import annotations

import json
from typing import Any

from services.ai.ai_providers import find_provider

from .base import _AiClientBase
from .models import (
    _encode_messages_tool_names,
    _encode_tool_name,
    _encode_tool_schemas,
    _uses_max_completion_tokens,
    is_reasoning_model,
)


def _data_uri_to_anthropic_image(url: str) -> dict[str, Any] | None:
    """将 `data:image/png;base64,...` 转为 Anthropic image block。"""
    if not url.startswith("data:") or ";base64," not in url:
        return None
    head, b64 = url.split(";base64,", 1)
    media_type = head[5:].strip() or "image/png"
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": media_type,
            "data": b64,
        },
    }


class _PayloadMixin(_AiClientBase):
    """为各协议请求构造 JSON payload。"""

    def _build_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        response_format: dict[str, Any] | None = None,
        stream: bool = False,
        include_stream_usage: bool = True,
        max_tokens: int | None = None,
    ) -> bytes:
        payload: dict[str, Any] = {
            "model": self._config.model,
            "messages": _encode_messages_tool_names(messages),
        }
        eff_max_tokens = int(max_tokens) if max_tokens is not None else int(self._config.max_tokens)
        if _uses_max_completion_tokens(self._config.model, self._config.provider):
            payload["max_completion_tokens"] = eff_max_tokens
        else:
            payload["max_tokens"] = eff_max_tokens

        if not is_reasoning_model(self._config.model):
            payload["temperature"] = float(self._config.temperature)
        encoded_tools = _encode_tool_schemas(tools)
        if encoded_tools:
            payload["tools"] = encoded_tools
        if tool_choice:
            payload["tool_choice"] = tool_choice
        if response_format:
            payload["response_format"] = response_format
        if stream:
            payload["stream"] = True
            preset = find_provider(self._config.provider)
            if include_stream_usage and (preset is None or preset.supports_stream_usage):
                payload["stream_options"] = {"include_usage": True}
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def _build_responses_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        stream: bool = False,
        max_tokens: int | None = None,
    ) -> bytes:
        instructions_parts: list[str] = []
        input_items: list[dict[str, Any]] = []
        for msg in messages:
            role = str(msg.get("role") or "user")
            content = msg.get("content")
            if role == "system":
                if isinstance(content, str) and content.strip():
                    instructions_parts.append(content)
                continue
            if role == "tool":
                input_items.append(
                    {
                        "type": "function_call_output",
                        "call_id": str(msg.get("tool_call_id") or ""),
                        "output": str(content or ""),
                    }
                )
                continue
            if role == "assistant" and msg.get("tool_calls"):
                if isinstance(content, str) and content.strip():
                    input_items.append({"role": "assistant", "content": content})
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    input_items.append(
                        {
                            "type": "function_call",
                            "call_id": str(tc.get("id") or ""),
                            "name": _encode_tool_name(str(fn.get("name") or "")),
                            "arguments": str(fn.get("arguments") or "{}"),
                        }
                    )
                continue
            if isinstance(content, list):
                converted_blocks: list[dict[str, Any]] = []
                for blk in content:
                    if not isinstance(blk, dict):
                        continue
                    btype = blk.get("type")
                    if btype == "text":
                        converted_blocks.append({"type": "input_text", "text": str(blk.get("text") or "")})
                    elif btype == "image_url":
                        img = blk.get("image_url") or {}
                        if isinstance(img, dict) and img.get("url"):
                            converted_blocks.append({"type": "input_image", "image_url": str(img["url"])})
                input_items.append({"role": role, "content": converted_blocks})
            else:
                input_items.append({"role": role, "content": str(content or "")})

        eff_max_tokens = int(max_tokens) if max_tokens is not None else int(self._config.max_tokens)
        payload: dict[str, Any] = {
            "model": self._config.model,
            "input": input_items,
            "max_output_tokens": eff_max_tokens,
            "store": False,
        }
        if instructions_parts:
            payload["instructions"] = "\n\n".join(instructions_parts)
        if not is_reasoning_model(self._config.model):
            payload["temperature"] = float(self._config.temperature)
        if tools:
            mapped_tools: list[dict[str, Any]] = []
            for t in tools:
                fn = t.get("function") if isinstance(t, dict) else None
                if isinstance(fn, dict):
                    mapped_tools.append(
                        {
                            "type": "function",
                            "name": _encode_tool_name(str(fn.get("name") or "")),
                            "description": str(fn.get("description") or ""),
                            "parameters": fn.get("parameters") or {"type": "object", "properties": {}},
                        }
                    )
            if mapped_tools:
                payload["tools"] = mapped_tools
        if tool_choice:
            payload["tool_choice"] = tool_choice
        if stream:
            payload["stream"] = True
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def _build_anthropic_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        stream: bool = False,
        max_tokens: int | None = None,
    ) -> bytes:
        system_parts: list[str] = []
        converted: list[dict[str, Any]] = []
        for msg in messages:
            role = str(msg.get("role") or "user")
            content = msg.get("content")
            if role == "system":
                if isinstance(content, str) and content.strip():
                    system_parts.append(content)
                continue
            if role == "tool":
                block = {
                    "type": "tool_result",
                    "tool_use_id": str(msg.get("tool_call_id") or ""),
                    "content": str(content or ""),
                }
                # 连续 tool_result 合并到同一 user 消息中
                if converted and converted[-1]["role"] == "user" and isinstance(converted[-1]["content"], list):
                    converted[-1]["content"].append(block)
                else:
                    converted.append({"role": "user", "content": [block]})
                continue
            if role == "assistant":
                blocks: list[dict[str, Any]] = []
                if isinstance(content, str) and content.strip():
                    blocks.append({"type": "text", "text": content})
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    raw_args = fn.get("arguments") or "{}"
                    try:
                        parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                    except json.JSONDecodeError:
                        parsed_args = {}
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": str(tc.get("id") or ""),
                            "name": _encode_tool_name(str(fn.get("name") or "")),
                            "input": parsed_args if isinstance(parsed_args, dict) else {},
                        }
                    )
                if blocks:
                    converted.append({"role": "assistant", "content": blocks})
                continue
            # user message
            if isinstance(content, list):
                u_blocks: list[dict[str, Any]] = []
                for blk in content:
                    if not isinstance(blk, dict):
                        continue
                    if blk.get("type") == "text":
                        u_blocks.append({"type": "text", "text": str(blk.get("text") or "")})
                    elif blk.get("type") == "image_url":
                        img = blk.get("image_url") or {}
                        if isinstance(img, dict) and img.get("url"):
                            ab = _data_uri_to_anthropic_image(str(img["url"]))
                            if ab:
                                u_blocks.append(ab)
                converted.append({"role": "user", "content": u_blocks or [{"type": "text", "text": ""}]})
            else:
                converted.append({"role": "user", "content": str(content or "")})

        # Anthropic 协议不传 temperature/top_p/top_k，避免 Claude 4.x 与思考模式参数冲突
        eff_max_tokens = int(max_tokens) if max_tokens is not None else int(self._config.max_tokens)
        payload: dict[str, Any] = {
            "model": self._config.model,
            "max_tokens": eff_max_tokens,
            "messages": converted,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if tools:
            a_tools: list[dict[str, Any]] = []
            for t in tools:
                fn = t.get("function") if isinstance(t, dict) else None
                if isinstance(fn, dict):
                    a_tools.append(
                        {
                            "name": _encode_tool_name(str(fn.get("name") or "")),
                            "description": str(fn.get("description") or ""),
                            "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
                        }
                    )
            if a_tools:
                payload["tools"] = a_tools
        if stream:
            payload["stream"] = True
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def _build_ollama_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        stream: bool = False,
        max_tokens: int | None = None,
    ) -> bytes:
        ollama_msgs: list[dict[str, Any]] = []
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            item = dict(msg)
            tcs = item.get("tool_calls")
            if isinstance(tcs, list) and tcs:
                norm_tcs: list[dict[str, Any]] = []
                for tc in tcs:
                    if not isinstance(tc, dict):
                        continue
                    fn = tc.get("function") or {}
                    raw_args = fn.get("arguments")
                    if isinstance(raw_args, str):
                        try:
                            parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                        except json.JSONDecodeError:
                            parsed_args = {}
                    elif isinstance(raw_args, dict):
                        parsed_args = raw_args
                    else:
                        parsed_args = {}
                    norm_tcs.append(
                        {
                            "function": {
                                "name": _encode_tool_name(str(fn.get("name") or "")),
                                "arguments": parsed_args if isinstance(parsed_args, dict) else {},
                            }
                        }
                    )
                item["tool_calls"] = norm_tcs
            ollama_msgs.append(item)
        ollama_payload: dict[str, Any] = {
            "model": self._config.model,
            "messages": ollama_msgs,
            "stream": stream,
        }
        encoded_tools = _encode_tool_schemas(tools)
        if encoded_tools:
            ollama_payload["tools"] = encoded_tools
        if max_tokens is not None:
            ollama_payload["options"] = {"num_predict": int(max_tokens)}
        return json.dumps(ollama_payload, ensure_ascii=False).encode("utf-8")
