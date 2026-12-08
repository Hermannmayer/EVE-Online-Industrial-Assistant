using Eve.Domain.Ai;

namespace Eve.Application.Ai;

/// <summary>一条对话消息。</summary>
/// <param name="Role">角色：system / user / assistant / tool。</param>
/// <param name="Content">正文。</param>
/// <param name="ToolCallId">tool 角色时对应的调用 id。</param>
public sealed record AiMessage(
    string Role,
    string Content,
    string? ToolCallId = null,
    IReadOnlyList<AiToolCall>? ToolCalls = null)
{
    /// <summary>造一条 user 消息。</summary>
    /// <param name="content">正文。</param>
    /// <returns>消息。</returns>
    public static AiMessage User(string content) => new("user", content);

    /// <summary>造一条 system 消息。</summary>
    /// <param name="content">正文。</param>
    /// <returns>消息。</returns>
    public static AiMessage System(string content) => new("system", content);
}

/// <summary>一次工具调用请求。</summary>
/// <param name="Id">调用 id，回传结果时要带。</param>
/// <param name="Name">工具名。</param>
/// <param name="ArgumentsJson">模型给的参数（JSON 字符串，**可能不合法**）。</param>
public sealed record AiToolCall(string Id, string Name, string ArgumentsJson);

/// <summary>token 用量。</summary>
/// <param name="Prompt">输入 tokens。</param>
/// <param name="Completion">输出 tokens。</param>
/// <param name="Total">合计。</param>
public sealed record AiUsage(int Prompt, int Completion, int Total);

/// <summary>一次对话的返回。</summary>
/// <param name="Content">正文。</param>
/// <param name="Reasoning">思考过程（DeepSeek 等推理模型的 <c>reasoning_content</c>）；空串表示该模型不返回。</param>
/// <param name="ToolCalls">模型请求的工具调用。</param>
/// <param name="Model">实际使用的模型。</param>
/// <param name="Usage">token 用量。</param>
public sealed record AiResponse(
    string Content,
    string Reasoning,
    IReadOnlyList<AiToolCall> ToolCalls,
    string Model,
    AiUsage Usage);

/// <summary>AI 调用失败。<c>Message</c> 是给用户看的中文文案。</summary>
public sealed class AiClientException : Exception
{
    /// <summary>创建异常。</summary>
    /// <param name="message">给用户看的说明。</param>
    /// <param name="retryable">是否值得重试。</param>
    public AiClientException(string message, bool retryable = false) : base(message)
        => Retryable = retryable;

    /// <summary>创建带内部异常的异常。</summary>
    /// <param name="message">给用户看的说明。</param>
    /// <param name="innerException">内部异常。</param>
    /// <param name="retryable">是否值得重试。</param>
    public AiClientException(string message, Exception innerException, bool retryable = false)
        : base(message, innerException) => Retryable = retryable;

    /// <summary>是否值得重试。</summary>
    /// <remarks>
    /// **4xx 一律不重试**：Key 错了、余额不足、模型名写错，重试一百次也是同样的结果，
    /// 只会让用户多等。只有 5xx 与网络错误值得再试一次。
    /// </remarks>
    public bool Retryable { get; }
}

/// <summary>OpenAI 兼容的聊天客户端。</summary>
/// <remarks>对外只抛 <see cref="AiClientException"/>；底层异常在实现内收敛成中文文案。</remarks>
public interface IAiClient
{
    /// <summary>发一次对话。</summary>
    /// <param name="messages">消息列表。</param>
    /// <param name="tools">可用工具定义（JSON 结构）；null 表示不带工具。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>模型返回。</returns>
    /// <remarks>副作用：发起 HTTP 请求。5xx 与网络错误会重试一次。</remarks>
    Task<AiResponse> ChatAsync(
        IReadOnlyList<AiMessage> messages,
        IReadOnlyList<object>? tools = null,
        CancellationToken cancellationToken = default);

    /// <summary>配置页的「测试连接」。</summary>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>是否成功与一段说明。</returns>
    /// <remarks>**不抛异常**：测试连接失败是预期结果，界面要显示原因而不是弹错误框。</remarks>
    Task<(bool Ok, string Message)> TestConnectionAsync(CancellationToken cancellationToken = default);

    /// <summary>拉服务商支持的模型 id（<c>GET {baseUrl}/models</c>）。</summary>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>去重排序后的模型 id。</returns>
    /// <remarks>非标准 OpenAI 兼容端点常常没有这个接口，此时抛异常并说明原因。</remarks>
    Task<IReadOnlyList<string>> ListModelsAsync(CancellationToken cancellationToken = default);
}
