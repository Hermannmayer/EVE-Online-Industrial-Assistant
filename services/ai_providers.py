"""AI 供应商预设：只预填 Base URL 与「是否支持获取模型列表」。

运行期仍以用户填的 base_url 为准；预设的作用是少打一次地址、并决定「获取模型」按钮
是否可用（部分厂商是私有协议，没有 OpenAI 兼容的 GET /models）。

参照同机问卷系统（SurveyKing）的 aiProviders.ts，地址按 2026-12 各厂公开文档登记。
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["AI_PROVIDERS", "AiProvider", "find_provider"]


@dataclass(frozen=True, slots=True)
class AiProvider:
    """一个供应商预设。"""

    id: str
    name: str
    base_url: str
    supports_model_list: bool = True
    custom: bool = False


AI_PROVIDERS: tuple[AiProvider, ...] = (
    AiProvider("deepseek", "DeepSeek", "https://api.deepseek.com/v1"),
    AiProvider("openai", "OpenAI", "https://api.openai.com/v1"),
    AiProvider("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/"),
    AiProvider("moonshot", "Moonshot / Kimi", "https://api.moonshot.cn/v1"),
    AiProvider("dashscope", "阿里云百炼", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    AiProvider("qianfan", "百度千帆", "https://qianfan.baidubce.com/v2"),
    AiProvider("hunyuan", "腾讯混元", "https://api.hunyuan.cloud.tencent.com/v1"),
    AiProvider("ark", "火山方舟 / 豆包", "https://ark.cn-beijing.volces.com/api/v3"),
    AiProvider("zhipu", "智谱 BigModel", "https://open.bigmodel.cn/api/paas/v4", supports_model_list=False),
    AiProvider("minimax", "MiniMax", "https://api.minimax.cn/v1"),
    AiProvider("siliconflow", "SiliconFlow", "https://api.siliconflow.cn/v1"),
    AiProvider("openrouter", "OpenRouter", "https://openrouter.ai/api/v1"),
    AiProvider("custom", "自定义", "", custom=True),
)


def find_provider(provider_id: str) -> AiProvider | None:
    """按 id 找预设；未知 id 返回 None（QML 侧回落到「自定义」）。"""
    for provider in AI_PROVIDERS:
        if provider.id == provider_id:
            return provider
    return None
