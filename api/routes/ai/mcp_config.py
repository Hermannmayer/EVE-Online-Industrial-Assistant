"""AI 配置读写、本地供应商探测、连通性测试、模型采集与用量统计路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from core.logger import log
from services.ai import ai_chat_store, ai_providers
from services.ai.ai_client import AiClient, AiClientError
from services.ai.ai_settings import (
    AiConfig,
    detect_local_providers,
    is_configured,
    load_ai_config,
    mask_key,
    save_ai_config,
)

from ._common import (
    _BASE_PROMPT_OVERHEAD_TOKENS,
    _build_config_from_payload,
    _estimate_message_tokens,
    _read_session_messages_readonly,
)

router = APIRouter()


@router.get("/config")
def get_ai_config() -> dict[str, Any]:
    """返回当前 AI 配置（API Key 脱敏）与可用供应商预设。"""
    cfg = load_ai_config()
    presets = []
    try:
        for p in ai_providers.AI_PROVIDERS:
            caps = ai_providers.infer_model_capabilities(p.id, p.default_model, protocol=p.protocol)
            presets.append(
                {
                    "id": p.id,
                    "name": p.name,
                    "base_url": p.base_url,
                    "default_model": p.default_model,
                    "fast_model": p.default_fast_model,
                    "protocol": p.protocol,
                    "supports_image": caps.supports_vision,
                    "context_window": caps.context_window,
                    "requires_key": p.requires_key,
                    "supports_model_list": p.supports_model_list,
                    "key_url": p.key_url,
                    "custom": p.custom,
                }
            )
    except Exception:
        log.warning("构建 AI 供应商预设列表失败", exc_info=True)
        presets = []
    return {
        "configured": is_configured(),
        "provider": cfg.provider,
        "protocol": cfg.protocol,
        "effective_protocol": cfg.effective_protocol,
        "base_url": cfg.base_url,
        "model": cfg.model,
        "fast_model": cfg.fast_model,
        "models": list(cfg.models),
        "api_key_masked": mask_key(cfg.api_key) if cfg.api_key else "",
        "has_api_key": bool(cfg.api_key),
        "max_tokens": cfg.max_tokens,
        "temperature": cfg.temperature,
        "price_in": cfg.price_in,
        "price_out": cfg.price_out,
        "context_window": cfg.context_window,
        "effective_context_window": cfg.effective_context_window,
        "model_context_windows": dict(cfg.model_context_windows),
        "supports_image": cfg.supports_image,
        "allow_lan": getattr(cfg, "allow_lan", False),
        "execution_mode": getattr(cfg, "execution_mode", "confirm"),
        "auto_compact_enabled": getattr(cfg, "auto_compact_enabled", True),
        "auto_compact_threshold": getattr(cfg, "auto_compact_threshold", 0.75),
        "compact_mode": getattr(cfg, "compact_mode", "extractive"),
        "popout_always_on_top": getattr(cfg, "popout_always_on_top", False),
        "popout_collapse_sidebar": getattr(cfg, "popout_collapse_sidebar", True),
        "providers": presets,
    }


@router.patch("/config")
def update_ai_config(payload: dict[str, Any]) -> dict[str, Any]:
    """更新并持久化 AI 模型配置（空 api_key 表示保留已有密钥）。"""
    cur = load_ai_config()
    next_cfg = _build_config_from_payload(cur, payload)
    save_ai_config(next_cfg)
    return {
        "ok": True,
        "configured": is_configured(),
        "model": next_cfg.model,
        "fast_model": next_cfg.fast_model,
        "protocol": next_cfg.protocol,
    }


@router.get("/detect-local")
def detect_local_ai() -> dict[str, Any]:
    """探测本机运行的 Ollama / LM Studio / vLLM 等本地推理服务。"""
    try:
        found = detect_local_providers()
        return {"items": found}
    except Exception as exc:
        log.warning("探测本地 AI 服务失败", exc_info=True)
        return {"items": [], "error": str(exc)}


@router.post("/test")
def test_ai_connection(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """真发一次轻量对话请求测试当前或传入 AI 配置的连通性。"""
    cur = load_ai_config()
    cfg = _build_config_from_payload(cur, payload or {})
    try:
        client = AiClient(cfg)
        ok, message = client.test_connection()
        return {"ok": bool(ok), "message": str(message)}
    except Exception as exc:
        log.warning("测试 AI 连通性异常", exc_info=True)
        return {"ok": False, "message": f"连接失败：{exc}"}


@router.post("/models")
def fetch_ai_models(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """拉取服务商可用模型列表与上下文窗口元数据，并持久化到 AI 配置。"""
    cur = load_ai_config()
    cfg = _build_config_from_payload(cur, payload or {})
    try:
        client = AiClient(cfg)
        models, ctx_map = client.list_models_with_meta()
    except AiClientError as exc:
        return {"ok": False, "models": [], "context_windows": {}, "message": str(exc)}
    except Exception as exc:
        log.warning("采集 AI 模型列表异常", exc_info=True)
        return {"ok": False, "models": [], "context_windows": {}, "message": f"拉取模型失败：{exc}"}

    merged_ctx = dict(cur.model_context_windows)
    merged_ctx.update(ctx_map)
    persisted = AiConfig(
        base_url=cur.base_url,
        model=cur.model,
        api_key=cur.api_key,
        max_tokens=cur.max_tokens,
        temperature=cur.temperature,
        price_in=cur.price_in,
        price_out=cur.price_out,
        timeout=cur.timeout,
        provider=cur.provider,
        models=list(models),
        supports_image=cur.supports_image,
        context_window=cur.context_window,
        allow_lan=cur.allow_lan,
        fast_model=cur.fast_model,
        protocol=cur.protocol,
        model_context_windows=merged_ctx,
        execution_mode=cur.execution_mode,
        auto_compact_enabled=cur.auto_compact_enabled,
        auto_compact_threshold=cur.auto_compact_threshold,
        compact_mode=cur.compact_mode,
        popout_always_on_top=cur.popout_always_on_top,
        popout_collapse_sidebar=cur.popout_collapse_sidebar,
    )
    save_ai_config(persisted)
    return {
        "ok": True,
        "models": models,
        "context_windows": ctx_map,
        "message": f"已采集 {len(models)} 个可用模型",
    }


@router.get("/usage")
def get_ai_usage(session_id: str | None = None) -> dict[str, Any]:
    """返回当日 token/费用统计以及指定（或当前活跃）会话上下文占用率。"""
    cfg = load_ai_config()
    usage = ai_chat_store.usage_today()
    text = ai_chat_store.usage_text()
    target_sid = (session_id or "").strip()
    if target_sid:
        messages = _read_session_messages_readonly(target_sid)
    else:
        messages = ai_chat_store.load_messages()
    ctx_tokens = _BASE_PROMPT_OVERHEAD_TOKENS + sum(_estimate_message_tokens(m) for m in messages)
    ctx_window = max(1, int(cfg.effective_context_window))
    ratio = round(ctx_tokens / ctx_window, 4)
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    cached_tokens = int(usage.get("cached_tokens") or 0)
    reasoning_tokens = int(usage.get("reasoning_tokens") or 0)
    return {
        "usage_today": usage,
        "usage_text": text,
        "call_count": int(usage.get("count") or 0),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cached_tokens": cached_tokens,
        "reasoning_tokens": reasoning_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "cost_cny": float(usage.get("cost_cny") or 0.0),
        "context_tokens": ctx_tokens,
        "base_overhead_tokens": _BASE_PROMPT_OVERHEAD_TOKENS,
        "context_window": ctx_window,
        "usage_ratio": ratio,
        "context_usage_ratio": ratio,
        "suggest_new_session": ratio >= 0.8,
    }
