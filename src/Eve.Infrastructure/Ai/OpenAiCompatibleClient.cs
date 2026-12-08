using System.Globalization;
using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Application.Ai;
using Eve.Domain.Ai;

namespace Eve.Infrastructure.Ai;

/// <summary>OpenAI 兼容的聊天客户端（<see cref="HttpClient"/> 实现）。</summary>
/// <remarks>
/// <para>对外只抛 <see cref="AiClientException"/>，消息是中文。这个类**不得出现</b> ESI 地址**
/// —— 两条网络路径混在一起后，排查「到底是模型服务的问题还是 EVE 服务器的问题」会很难。</para>
/// <para>
/// **重试策略**：最多重试 1 次，且**只对 5xx 与网络错误**。
/// 4xx 是配置/参数问题（Key 错了、余额不足、模型名写错），重试没有意义。
/// </para>
/// </remarks>
public sealed class OpenAiCompatibleClient : IAiClient
{
    /// <summary>最大重试次数（与 v1 一致）。</summary>
    private const int MaxRetries = 1;

    private static readonly JsonSerializerOptions SerializerOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        PropertyNameCaseInsensitive = true,
    };

    private readonly HttpClient _http;
    private readonly AiConfig _config;

    /// <summary>创建客户端。</summary>
    /// <param name="http">HTTP 客户端。</param>
    /// <param name="config">AI 配置（不可变，改配置就换一个新实例）。</param>
    public OpenAiCompatibleClient(HttpClient http, AiConfig config)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(config);
        _http = http;
        _config = config;
    }

    /// <inheritdoc />
    public async Task<AiResponse> ChatAsync(
        IReadOnlyList<AiMessage> messages,
        IReadOnlyList<object>? tools = null,
        CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(messages);

        if (!_config.IsConfigured)
        {
            throw new AiClientException("还没配置 API Key，先在设置里填一个。");
        }

        var payload = BuildPayload(messages, tools);
        var url = $"{_config.BaseUrl.TrimEnd('/')}/chat/completions";
        var body = JsonSerializer.Serialize(payload, SerializerOptions);

        string lastError = "AI 调用失败。";
        for (var attempt = 0; attempt <= MaxRetries; attempt++)
        {
            try
            {
                var raw = await PostAsync(url, body, cancellationToken).ConfigureAwait(false);
                return Parse(raw);
            }
            catch (AiClientException ex) when (ex.Retryable)
            {
                lastError = ex.Message;
            }
        }

        throw new AiClientException(lastError);
    }

    /// <inheritdoc />
    public async Task<(bool Ok, string Message)> TestConnectionAsync(
        CancellationToken cancellationToken = default)
    {
        try
        {
            var response = await ChatAsync(
                [AiMessage.User("ping")],
                tools: null,
                cancellationToken).ConfigureAwait(false);

            var model = string.IsNullOrWhiteSpace(response.Model) ? _config.Model : response.Model;
            return (true, $"连接正常 · {model} · {response.Usage.Total} tokens");
        }
        catch (AiClientException ex)
        {
            return (false, ex.Message);
        }
    }

    /// <inheritdoc />
    public async Task<IReadOnlyList<string>> ListModelsAsync(
        CancellationToken cancellationToken = default)
    {
        if (!_config.IsConfigured)
        {
            throw new AiClientException("还没配置 API Key，先在设置里填一个。");
        }

        var url = $"{_config.BaseUrl.TrimEnd('/')}/models";

        using var request = new HttpRequestMessage(HttpMethod.Get, url);
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", _config.ApiKey);
        request.Headers.TryAddWithoutValidation("User-Agent", "EVE-Industrial-Assistant/ai");

        string raw;
        try
        {
            using var response = await _http.SendAsync(request, cancellationToken).ConfigureAwait(false);
            if (!response.IsSuccessStatusCode)
            {
                throw new AiClientException(
                    DescribeHttpFailure((int)response.StatusCode, await ReadDetailAsync(response, cancellationToken)
                        .ConfigureAwait(false)),
                    retryable: false);
            }

            raw = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
        }
        catch (HttpRequestException ex)
        {
            throw new AiClientException("连不上模型服务，检查网络或 Base URL。", ex, retryable: true);
        }

        try
        {
            var node = JsonNode.Parse(raw);
            var data = node?["data"] as JsonArray;
            var models = new SortedSet<string>(StringComparer.Ordinal);
            foreach (var row in data ?? [])
            {
                if (row?["id"]?.GetValue<string>() is { Length: > 0 } id)
                {
                    models.Add(id);
                }
            }

            if (models.Count == 0)
            {
                throw new AiClientException(
                    "服务商没有返回任何模型，可能不是标准 OpenAI 兼容端点（需要支持 GET /models）。");
            }

            return models.ToList();
        }
        catch (JsonException ex)
        {
            throw new AiClientException("模型列表不是 JSON，可能 Base URL 填错了。", ex);
        }
    }

    /// <summary>拼请求体。</summary>
    private JsonObject BuildPayload(IReadOnlyList<AiMessage> messages, IReadOnlyList<object>? tools)
    {
        var array = new JsonArray();
        foreach (var message in messages)
        {
            var item = new JsonObject
            {
                ["role"] = message.Role,
                ["content"] = message.Content,
            };

            if (message.ToolCallId is { Length: > 0 } callId)
            {
                item["tool_call_id"] = callId;
            }

            // **assistant 消息必须带回自己上一轮要调的 tool_calls**。
            // 不带的话，模型看到的是「我说了一段话，然后有人丢给我一堆工具结果」——
            // 它无法把这些结果对应到自己刚才的请求上，表现就是反复重调同一个工具
            // 或答非所问。这是 OpenAI 协议里 tool 消息能生效的前提。
            if (message.ToolCalls is { Count: > 0 } toolCalls)
            {
                var calls = new JsonArray();
                foreach (var call in toolCalls)
                {
                    calls.Add(new JsonObject
                    {
                        ["id"] = call.Id,
                        ["type"] = "function",
                        ["function"] = new JsonObject
                        {
                            ["name"] = call.Name,
                            ["arguments"] = call.ArgumentsJson,
                        },
                    });
                }

                item["tool_calls"] = calls;
            }

            array.Add(item);
        }

        var payload = new JsonObject
        {
            ["model"] = _config.Model,
            ["messages"] = array,
            ["max_tokens"] = _config.MaxTokens,
            ["temperature"] = _config.Temperature,
        };

        if (tools is { Count: > 0 })
        {
            payload["tools"] = JsonSerializer.SerializeToNode(tools, SerializerOptions);
        }

        return payload;
    }

    /// <summary>发 POST 并返回响应正文。</summary>
    private async Task<string> PostAsync(string url, string body, CancellationToken cancellationToken)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, url)
        {
            Content = new StringContent(body, Encoding.UTF8, "application/json"),
        };
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", _config.ApiKey);
        request.Headers.TryAddWithoutValidation("User-Agent", "EVE-Industrial-Assistant/ai");

        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        timeout.CancelAfter(_config.Timeout);

        try
        {
            using var response = await _http.SendAsync(request, timeout.Token).ConfigureAwait(false);
            var detail = await ReadDetailAsync(response, cancellationToken).ConfigureAwait(false);

            if (!response.IsSuccessStatusCode)
            {
                var code = (int)response.StatusCode;
                throw new AiClientException(
                    DescribeHttpFailure(code, detail),
                    // 5xx 值得重试；4xx 是配置问题，重试一百次也一样。
                    retryable: code >= 500);
            }

            return detail;
        }
        catch (HttpRequestException ex)
        {
            throw new AiClientException("连不上模型服务，检查网络或 Base URL。", ex, retryable: true);
        }
        catch (OperationCanceledException ex) when (!cancellationToken.IsCancellationRequested)
        {
            throw new AiClientException(
                $"模型服务超时（{_config.Timeout.TotalSeconds:0} 秒）。", ex, retryable: true);
        }
    }

    /// <summary>读响应正文；失败时返回空串而不是再抛。</summary>
    private static async Task<string> ReadDetailAsync(
        HttpResponseMessage response,
        CancellationToken cancellationToken)
    {
        try
        {
            var text = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
            return text.Length > 300 ? text[..300] : text;
        }
        catch (HttpRequestException)
        {
            return string.Empty;
        }
        catch (ObjectDisposedException)
        {
            return string.Empty;
        }
    }

    /// <summary>把 HTTP 状态码翻成人话。</summary>
    /// <param name="code">状态码。</param>
    /// <param name="detail">响应正文片段。</param>
    /// <returns>给用户看的文案。</returns>
    /// <remarks>用户看不懂 401，更看不懂 <c>{&quot;error&quot;:{&quot;message&quot;:&quot;Invalid API key&quot;}}</c>。纯函数。</remarks>
    public static string DescribeHttpFailure(int code, string detail)
    {
        var baseMessage = code switch
        {
            400 => "请求格式不对（可能是模型名写错了）",
            401 => "API Key 无效或已过期",
            402 => "账户余额不足",
            403 => "没有权限访问该模型",
            404 => "Base URL 或模型名不存在",
            429 => "请求太频繁，稍后再试",
            _ => $"模型服务返回 {code}",
        };

        return string.IsNullOrWhiteSpace(detail) ? baseMessage : $"{baseMessage}：{detail}";
    }

    /// <summary>解析模型返回。</summary>
    private AiResponse Parse(string raw)
    {
        JsonNode? root;
        try
        {
            root = JsonNode.Parse(raw);
        }
        catch (JsonException ex)
        {
            throw new AiClientException("模型服务返回的不是 JSON。", ex);
        }

        var choice = root?["choices"]?[0];
        var message = choice?["message"];

        var content = message?["content"]?.GetValue<string>() ?? string.Empty;
        var reasoning = message?["reasoning_content"]?.GetValue<string>() ?? string.Empty;
        var model = root?["model"]?.GetValue<string>() ?? _config.Model;

        var calls = new List<AiToolCall>();
        if (message?["tool_calls"] is JsonArray toolCalls)
        {
            foreach (var call in toolCalls)
            {
                var function = call?["function"];
                var name = function?["name"]?.GetValue<string>();
                if (string.IsNullOrWhiteSpace(name))
                {
                    continue;
                }

                calls.Add(new AiToolCall(
                    call?["id"]?.GetValue<string>() ?? string.Empty,
                    name,
                    function?["arguments"]?.GetValue<string>() ?? "{}"));
            }
        }

        var usage = root?["usage"];
        var prompt = usage?["prompt_tokens"]?.GetValue<int>() ?? 0;
        var completion = usage?["completion_tokens"]?.GetValue<int>() ?? 0;
        var total = usage?["total_tokens"]?.GetValue<int>() ?? (prompt + completion);

        return new AiResponse(
            content,
            reasoning,
            calls,
            model,
            new AiUsage(prompt, completion, total));
    }
}
