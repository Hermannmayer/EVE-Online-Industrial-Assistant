using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Application.Ai;
using Eve.Application.Ai.Tools;

namespace Eve.Infrastructure.Ai;

/// <summary>对话编排：模型 ↔ 工具的循环。</summary>
/// <remarks>
/// <para>
/// 两个上限都照抄 v1 的实测值：
/// </para>
/// <list type="bullet">
/// <item><description>**16 轮**工具调用：6 轮偏紧（「能造什么」要查库存/蓝图/行情/计划，
/// 正常就会超），超了整轮失败，用户看到的是「工具调用超过 N 轮，已中断」。</description></item>
/// <item><description>**8000 字符**截断：库存清单可能 200 行，全塞进 prompt 会一次烧光上下文。</description></item>
/// </list>
/// </remarks>
public sealed class AiChatService : IAiChatService
{
    /// <summary>最多几轮工具调用（防死循环）。</summary>
    public const int MaxToolRounds = 16;

    /// <summary>单次工具结果进 prompt 前的截断长度（字符）。</summary>
    public const int MaxToolResultChars = 8000;

    private readonly IAiClient _client;
    private readonly IAiToolRegistry _tools;

    /// <summary>创建服务。</summary>
    /// <param name="client">模型客户端。</param>
    /// <param name="tools">工具注册表。</param>
    public AiChatService(IAiClient client, IAiToolRegistry tools)
    {
        ArgumentNullException.ThrowIfNull(client);
        ArgumentNullException.ThrowIfNull(tools);
        _client = client;
        _tools = tools;
    }

    /// <inheritdoc />
    public async Task<AiChatTurn> AskAsync(
        IReadOnlyList<AiMessage> history,
        string userMessage,
        IProgress<string>? onToolCall = null,
        CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(history);
        ArgumentException.ThrowIfNullOrWhiteSpace(userMessage);

        var messages = new List<AiMessage>(history.Count + 2)
        {
            AiMessage.System(AiSystemPrompt.Default),
        };
        messages.AddRange(history);
        messages.Add(AiMessage.User(userMessage));

        var schemas = _tools.Schemas().Cast<object>().ToList();
        var answers = new List<string>();
        var reasoning = new List<string>();
        var toolCallCount = 0;
        var promptTokens = 0;
        var completionTokens = 0;

        for (var round = 0; round < MaxToolRounds; round++)
        {
            cancellationToken.ThrowIfCancellationRequested();

            var response = await _client
                .ChatAsync(messages, schemas, cancellationToken)
                .ConfigureAwait(false);

            promptTokens += response.Usage.Prompt;
            completionTokens += response.Usage.Completion;

            if (!string.IsNullOrWhiteSpace(response.Reasoning))
            {
                reasoning.Add(response.Reasoning);
            }

            if (!string.IsNullOrWhiteSpace(response.Content))
            {
                answers.Add(response.Content);
            }

            // 不再要工具 → 这一轮结束。
            if (response.ToolCalls.Count == 0)
            {
                return new AiChatTurn(
                    answers.Count == 0 ? null : string.Join("\n", answers),
                    string.Join("\n", reasoning),
                    toolCallCount,
                    promptTokens,
                    completionTokens,
                    Interrupted: false);
            }

            // 把模型这条带工具调用的回复连 tool_calls 一起记进历史。
            // **只记 content 不记 tool_calls 是个隐蔽的坏法**：模型无法把后面的
            // 工具结果对应到自己刚才的请求上，表现是反复重调同一个工具或答非所问，
            // 而日志里看起来「消息顺序完全正常」。
            messages.Add(new AiMessage(
                "assistant",
                response.Content ?? string.Empty,
                ToolCalls: response.ToolCalls.Cast<AiToolCall>().ToList()));

            foreach (var call in response.ToolCalls)
            {
                cancellationToken.ThrowIfCancellationRequested();
                toolCallCount++;
                onToolCall?.Report(call.Name);

                var result = await ExecuteToolAsync(call, cancellationToken).ConfigureAwait(false);
                messages.Add(new AiMessage("tool", result, call.Id));
            }
        }

        // 轮次用尽：把已有正文返回，并标记中断 —— 让用户知道答案可能不完整。
        return new AiChatTurn(
            answers.Count == 0 ? null : string.Join("\n", answers),
            string.Join("\n", reasoning),
            toolCallCount,
            promptTokens,
            completionTokens,
            Interrupted: true);
    }

    /// <summary>执行一次工具调用，返回进 prompt 的 JSON 文本。</summary>
    private async Task<string> ExecuteToolAsync(AiToolCall call, CancellationToken cancellationToken)
    {
        IReadOnlyDictionary<string, JsonNode?>? arguments;
        try
        {
            // 模型给的 arguments 是字符串，**可能不是合法 JSON**。
            // 解析失败就当作空参数，让注册表给出「缺少必填参数」这种可纠正的提示。
            arguments = string.IsNullOrWhiteSpace(call.ArgumentsJson)
                ? null
                : JsonNode.Parse(call.ArgumentsJson) is JsonObject obj
                    ? obj.ToDictionary(pair => pair.Key, pair => pair.Value)
                    : null;
        }
        catch (JsonException)
        {
            arguments = null;
        }

        var result = await _tools
            .CallAsync(call.Name, arguments, cancellationToken)
            .ConfigureAwait(false);

        var payload = new JsonObject
        {
            ["ok"] = result.Ok,
            ["data"] = JsonSerializer.SerializeToNode(result.Data),
            ["error"] = result.Error,
            ["meta"] = new JsonObject
            {
                ["tool"] = result.Meta.Tool,
                ["rows"] = result.Meta.Rows,
                ["truncated"] = result.Meta.Truncated,
                ["source"] = result.Meta.Source,
                ["as_of"] = result.Meta.AsOf,
            },
        };

        var text = payload.ToJsonString();

        // 截断必须留一句说明：模型看到「刚好 8000 字符」会以为数据完整，
        // 而实际后面还有。明确告诉它被截了。
        return text.Length <= MaxToolResultChars
            ? text
            : text[..MaxToolResultChars]
                + $"\n…（结果过长已截断，原始 {text.Length} 字符。如需完整数据请缩小查询范围）";
    }
}
