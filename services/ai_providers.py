"""AI 供应商预设与模型能力画像。

运行期仍以用户填的 base_url 为准；预设负责预填地址、协议驱动、是否需要 Key、
是否支持 GET /models 以及参考的密钥申请页。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "AI_PROVIDERS",
    "AiProvider",
    "ModelProfile",
    "find_provider",
    "infer_model_capabilities",
]

_VISION_RE = re.compile(
    r"(?:^|[-_/.:])(?:gpt-4o|gpt-4\.1|gpt-5|o1|o3|o4|claude-3|claude-4|gemini|vl|vision|pixtral|llava|minicpm-v|qwen2\.5-vl|qwen3-vl|glm-4v|doubao-.*vision)(?:$|\b|[-_/.:])",
    re.IGNORECASE,
)
_REASONING_RE = re.compile(
    r"(?:^|[-_/.:])(?:o1|o3|o4|gpt-5|deepseek-r1|deepseek-reasoner|r1-distill|qwq|qwen3.*think|gemini-2\.5|gemini-3|claude-.*think)(?:$|\b|[-_/.:])",
    re.IGNORECASE,
)
_NO_TEMP_RE = re.compile(
    r"(?:^|[-_/.:])(?:o1|o3|o4|gpt-5|deepseek-r1|deepseek-reasoner|qwq|claude-4|claude-.*think)(?:$|\b|[-_/.:])",
    re.IGNORECASE,
)
_MAX_COMPLETION_TOKENS_RE = re.compile(
    r"(?:^|[-_/.:])(?:o1|o3|o4|gpt-5)(?:$|\b|[-_/.:])",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class AiProvider:
    """一个供应商预设（声明式配置，消除运行期硬编码 if/else）。"""

    id: str
    name: str
    base_url: str
    supports_model_list: bool = True
    custom: bool = False
    #: 协议驱动：openai_chat | openai_responses | anthropic_messages | local_http
    protocol: str = "openai_chat"
    requires_key: bool = True
    supports_stream_usage: bool = True
    key_url: str = ""
    default_model: str = ""
    default_fast_model: str = ""


@dataclass(frozen=True, slots=True)
class ModelProfile:
    """单个模型的能力画像（自动探测 + 用户手选覆盖的统一契约）。"""

    provider_id: str
    model_id: str
    protocol: str
    supports_vision: bool = False
    supports_tools: bool = True
    supports_reasoning: bool = False
    supports_temperature: bool = True
    supports_stream_usage: bool = True
    max_tokens_param: str = "max_tokens"
    context_window: int = 0


AI_PROVIDERS: tuple[AiProvider, ...] = (
    AiProvider(
        "deepseek",
        "DeepSeek",
        "https://api.deepseek.com/v1",
        key_url="https://platform.deepseek.com/api_keys",
        default_model="deepseek-chat",
        default_fast_model="deepseek-chat",
    ),
    AiProvider(
        "openai",
        "OpenAI",
        "https://api.openai.com/v1",
        protocol="openai_chat",
        key_url="https://platform.openai.com/api-keys",
        default_model="gpt-4o-mini",
        default_fast_model="gpt-4o-mini",
    ),
    AiProvider(
        "openai_responses",
        "OpenAI (Responses API)",
        "https://api.openai.com/v1",
        protocol="openai_responses",
        key_url="https://platform.openai.com/api-keys",
        default_model="gpt-5-mini",
        default_fast_model="gpt-5-mini",
    ),
    AiProvider(
        "anthropic",
        "Anthropic Claude",
        "https://api.anthropic.com/v1",
        protocol="anthropic_messages",
        supports_model_list=True,
        supports_stream_usage=False,
        key_url="https://console.anthropic.com/settings/keys",
        default_model="claude-sonnet-4-5",
        default_fast_model="claude-haiku-4-5",
    ),
    AiProvider(
        "gemini",
        "Google Gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        key_url="https://aistudio.google.com/apikey",
        default_model="gemini-2.5-flash",
        default_fast_model="gemini-2.5-flash",
    ),
    AiProvider(
        "moonshot",
        "Moonshot / Kimi",
        "https://api.moonshot.cn/v1",
        key_url="https://platform.moonshot.cn/console/api-keys",
        default_model="moonshot-v1-auto",
    ),
    AiProvider(
        "dashscope",
        "阿里云百炼",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        key_url="https://bailian.console.aliyun.com/",
        default_model="qwen-plus",
        default_fast_model="qwen-turbo",
    ),
    AiProvider(
        "qianfan",
        "百度千帆",
        "https://qianfan.baidubce.com/v2",
        key_url="https://console.bce.baidu.com/qianfan/",
    ),
    AiProvider(
        "hunyuan",
        "腾讯混元",
        "https://api.hunyuan.cloud.tencent.com/v1",
        key_url="https://console.cloud.tencent.com/hunyuan",
    ),
    AiProvider(
        "ark",
        "火山方舟 / 豆包",
        "https://ark.cn-beijing.volces.com/api/v3",
        key_url="https://console.volcengine.com/ark",
    ),
    AiProvider(
        "zhipu",
        "智谱 BigModel",
        "https://open.bigmodel.cn/api/paas/v4",
        supports_model_list=False,
        key_url="https://open.bigmodel.cn/usercenter/apikeys",
        default_model="glm-4-plus",
        default_fast_model="glm-4-flash",
    ),
    AiProvider(
        "minimax",
        "MiniMax",
        "https://api.minimax.cn/v1",
        key_url="https://platform.minimaxi.com/",
    ),
    AiProvider(
        "siliconflow",
        "SiliconFlow / 硅基流动",
        "https://api.siliconflow.cn/v1",
        key_url="https://cloud.siliconflow.cn/account/ak",
        default_model="deepseek-ai/DeepSeek-V3",
    ),
    AiProvider(
        "openrouter",
        "OpenRouter",
        "https://openrouter.ai/api/v1",
        key_url="https://openrouter.ai/keys",
        default_model="deepseek/deepseek-chat",
    ),
    AiProvider(
        "ollama",
        "Ollama（本地免费）",
        "http://127.0.0.1:11434/v1",
        protocol="local_http",
        requires_key=False,
        supports_stream_usage=False,
        default_model="qwen2.5:7b",
    ),
    AiProvider(
        "lmstudio",
        "LM Studio（本地免费）",
        "http://127.0.0.1:1234/v1",
        protocol="local_http",
        requires_key=False,
        supports_stream_usage=False,
    ),
    AiProvider("custom", "自定义", "", custom=True),
)


def find_provider(provider_id: str) -> AiProvider | None:
    """按 id 找预设；未知 id 返回 None（QML 侧回落到「自定义」）。"""
    for provider in AI_PROVIDERS:
        if provider.id == provider_id:
            return provider
    return None


def infer_model_capabilities(provider_id: str, model_id: str, *, protocol: str = "") -> ModelProfile:
    """根据供应商与模型名启发式推断能力画像（UI 仍允许用户手动覆盖）。"""
    preset = find_provider(provider_id)
    eff_protocol = (protocol or (preset.protocol if preset else "") or "openai_chat").strip()
    name = (model_id or "").strip()

    is_reasoning = bool(_REASONING_RE.search(name))
    supports_vision = bool(_VISION_RE.search(name))
    if provider_id == "ark" and "doubao" not in name.lower():
        supports_vision = False

    supports_temp = eff_protocol != "anthropic_messages" and not bool(_NO_TEMP_RE.search(name))
    max_tokens_param = "max_tokens"
    if eff_protocol == "openai_responses":
        max_tokens_param = "max_output_tokens"
    elif (
        eff_protocol == "openai_chat" and provider_id in ("openai", "custom") and _MAX_COMPLETION_TOKENS_RE.search(name)
    ):
        max_tokens_param = "max_completion_tokens"

    ctx = 0
    low = name.lower()
    if "gemini-2.5" in low or "gemini-3" in low:
        ctx = 1_000_000
    elif "claude" in low:
        ctx = 200_000
    elif "gpt-4o" in low or "gpt-4.1" in low or "gpt-5" in low or "o3" in low or "o4" in low:
        ctx = 128_000
    elif "deepseek" in low or "qwen" in low or "glm-4" in low:
        ctx = 64_000

    return ModelProfile(
        provider_id=provider_id or "custom",
        model_id=name,
        protocol=eff_protocol,
        supports_vision=supports_vision,
        supports_tools=True,
        supports_reasoning=is_reasoning,
        supports_temperature=supports_temp,
        supports_stream_usage=preset.supports_stream_usage if preset else True,
        max_tokens_param=max_tokens_param,
        context_window=ctx,
    )
