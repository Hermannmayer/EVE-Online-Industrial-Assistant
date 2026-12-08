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
            // **Data 已经是 JsonNode 时直接放，不要二次序列化**。
            // SerializeToNode(JsonObject) 会把它序列化成一个字符串节点，
            // 结果是 data 变成 "[{...}]" 这样一串文本 —— 模型能读，
            // 但截断逻辑找不到 data.rows（类型不对），永远走 fallback。
            ["data"] = result.Data is JsonNode node
                ? node
                : JsonSerializer.SerializeToNode(result.Data),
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

        if (text.Length <= MaxToolResultChars)
        {
            return text;
        }

        // **不能对 JSON 做字符切片**。
        // text[..8000] 会切在任意位置：可能切断转义序列（中文多的结果必然如此），
        // 也可能切在字符串中间或对象中途。结果是模型收到**语法错误的 JSON**，
        // 不是「不完整但可用」，而是彻底解析失败 —— 看起来像模型坏了。
        //
        // 正确做法：砍掉数组尾部元素，保持 JSON 结构完整。
        if (payload["data"] is JsonObject data
            && data["rows"] is JsonArray rows
            && rows.Count > 0)
        {
            while (rows.Count > 1 && payload.ToJsonString().Length > MaxToolResultChars)
            {
                rows.RemoveAt(rows.Count - 1);
            }

            payload["meta"]!["truncated"] = true;
            payload["meta"]!["truncation_note"] =
                $"结果过长，已只保留前 {rows.Count} 条。如需更多请缩小查询范围。";

            var trimmed = payload.ToJsonString();
            if (trimmed.Length <= MaxToolResultChars)
            {
                return trimmed;
            }
        }

        // 没有可裁剪的数组（或裁到 1 条仍超限）：给结构完整的降级响应，而不是半截 JSON。
        var fallback = new JsonObject
        {
            ["ok"] = false,
            ["error"] = "结果过大且无法安全截断，请缩小查询范围",
            ["meta"] = new JsonObject { ["truncated"] = true },
        };

        return fallback.ToJsonString();
    }
}
