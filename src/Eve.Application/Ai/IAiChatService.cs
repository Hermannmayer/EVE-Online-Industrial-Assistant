using Eve.Application.Ai.Tools;

namespace Eve.Application.Ai;

/// <summary>一轮对话的产出。</summary>
/// <param name="Answer">模型最终回答；没有正文时为 null。</param>
/// <param name="Reasoning">思考过程；模型不返回时为空串。</param>
/// <param name="ToolCalls">实际调用的工具次数。</param>
/// <param name="PromptTokens">输入 tokens 累计。</param>
/// <param name="CompletionTokens">输出 tokens 累计。</param>
/// <param name="Interrupted">是否因轮次上限被中断。</param>
public sealed record AiChatTurn(
    string? Answer,
    string Reasoning,
    int ToolCalls,
    int PromptTokens,
    int CompletionTokens,
    bool Interrupted);

/// <summary>带工具调用的对话编排。</summary>
/// <remarks>
/// <para>
/// 一轮对话的循环：模型 → 要调工具 → 执行 → 结果回灌 → 模型再答，直到模型不再要工具。
/// </para>
/// <para>
/// **轮次上限是必须的**（v1 的 MAX_TOOL_ROUNDS = 16）：
/// 模型可能陷进「反复查同一个数据」的循环。上限 6 轮偏紧（v1 注释实测：
/// 问「能造什么」要查库存/蓝图/行情/计划，正常就会超），16 轮够用。
/// </para>
/// <para>
/// **单次工具结果要截断**（v1 是 8000 字符）：库存清单可能有 200 行，
/// 全塞进 prompt 会一次烧光上下文。
/// </para>
/// </remarks>
public interface IAiChatService
{
    /// <summary>发起一轮对话。</summary>
    /// <param name="history">历史消息（不含本轮 user 输入）。</param>
    /// <param name="userMessage">用户这一句。</param>
    /// <param name="onToolCall">每次调用工具的进度回调（工具名）；可选。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>本轮产出。</returns>
    /// <remarks>副作用：调模型服务、读本地库（经工具）。</remarks>
    Task<AiChatTurn> AskAsync(
        IReadOnlyList<AiMessage> history,
        string userMessage,
        IProgress<string>? onToolCall = null,
        CancellationToken cancellationToken = default);
}

/// <summary>系统提示词。</summary>
/// <remarks>
/// **集中在一处**（i18n 要求）：将来做多语言时只换这里，不用改编排逻辑。
/// 内容与 v1 的 SYSTEM_PROMPT 保持同一约束。
/// </remarks>
public static class AiSystemPrompt
{
    /// <summary>默认系统提示词。</summary>
    /// <remarks>
    /// <para>约束的核心是「数字必须来自工具」：模型可以选工具、可以解说，
    /// 但不许自己算或猜。这是这个功能可信的基础。
    /// </para>
    /// <para>纯常量，无副作用。</para>
    /// </remarks>
    public const string Default = """
        你是「EVE 商人助手」内置的工业数据分析助手，运行在用户本机的桌面程序里。

        ## 能力边界
        - 你只能通过提供的工具读取本地数据。**任何数字都必须来自工具返回**，不要自己算、不要凭印象说。
        - 工具返回的 meta.as_of 是价格快照时间。说价格时必须带上这个时间，否则用户会以为是现价。
        - 工具返回 null 表示「没有这个数据」，不是 0。不要把 null 说成 0。

        ## 回答方式
        - 先说结论，再给依据。依据里带上具体数字。
        - 数据不足时直说缺什么，不要编一个看起来合理的答案。
        - 用户问「能造什么」「还缺什么」时，先查库存与蓝图，别直接猜。
        """;
}
