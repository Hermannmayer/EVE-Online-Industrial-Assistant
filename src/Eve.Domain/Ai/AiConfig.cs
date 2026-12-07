namespace Eve.Domain.Ai;

/// <summary>一次对话需要的全部 AI 配置。</summary>
/// <param name="BaseUrl">OpenAI 兼容端点的根地址。</param>
/// <param name="Model">模型 id。</param>
/// <param name="ApiKey">API Key（内存里是明文，落盘由存储层加密）。</param>
/// <param name="MaxTokens">单次输出上限。</param>
/// <param name="Temperature">采样温度。</param>
/// <param name="PriceIn">输入参考价（元 / 百万 token）。</param>
/// <param name="PriceOut">输出参考价（元 / 百万 token）。</param>
/// <param name="Timeout">单次请求超时。</param>
/// <param name="Provider">供应商预设 id，仅用于回显与预填；运行期以 <paramref name="BaseUrl"/> 为准。</param>
/// <param name="SupportsImage">当前模型能否吃图片（模型能力接口不统一，由用户勾选）。</param>
/// <param name="ContextWindow">上下文窗口（tokens），0 = 未知；仅用于提示，不参与计价。</param>
public sealed record AiConfig(
    string BaseUrl,
    string Model,
    string ApiKey,
    int MaxTokens,
    double Temperature,
    double PriceIn,
    double PriceOut,
    TimeSpan Timeout,
    string Provider,
    bool SupportsImage,
    int ContextWindow)
{
    /// <summary>默认端点。</summary>
    public const string DefaultBaseUrl = "https://api.deepseek.com/v1";

    /// <summary>默认模型。</summary>
    public const string DefaultModel = "deepseek-chat";

    /// <summary>默认输入价（元 / 百万 token）。</summary>
    public const double DefaultPriceIn = 1.0;

    /// <summary>默认输出价（元 / 百万 token）。</summary>
    public const double DefaultPriceOut = 4.0;

    /// <summary>默认单次输出上限。</summary>
    /// <remarks>
    /// **4000 而不是 1200**（v1 的教训）：模型先吐工具调用、再吐正文，
    /// 预算常在工具段就烧完，于是用户看到「调了 13 个工具 · 39046 tokens」
    /// 加上「（模型没有返回内容）」——看起来像模型坏了，其实是预算不够。
    /// </remarks>
    public const int DefaultMaxTokens = 4000;

    /// <summary>默认采样温度。</summary>
    public const double DefaultTemperature = 0.3;

    /// <summary>默认超时。</summary>
    public static TimeSpan DefaultTimeout { get; } = TimeSpan.FromSeconds(20);

    /// <summary>默认配置：有端点与模型，但没有 Key。</summary>
    public static AiConfig Default { get; } = new(
        DefaultBaseUrl,
        DefaultModel,
        string.Empty,
        DefaultMaxTokens,
        DefaultTemperature,
        DefaultPriceIn,
        DefaultPriceOut,
        DefaultTimeout,
        "custom",
        SupportsImage: false,
        ContextWindow: 0);

    /// <summary>有 Key 才算配置好。</summary>
    /// <remarks>空 Key 调出去只会拿到 401 —— 与其发一个注定失败的请求，不如先在界面上拦住。</remarks>
    public bool IsConfigured => !string.IsNullOrWhiteSpace(ApiKey);

    /// <summary>把 Key 打码成 <c>sk-…abcd</c>。</summary>
    /// <param name="apiKey">原始 Key。</param>
    /// <returns>打码后的字符串；短到没法打码时只回圆点。</returns>
    /// <remarks>
    /// 短 Key 不露任何字符：露头 3 位加尾 4 位，对一个 8 字符的 Key 等于露光。
    /// 纯函数，无副作用。
    /// </remarks>
    public static string MaskKey(string? apiKey)
    {
        var text = apiKey?.Trim() ?? string.Empty;
        if (text.Length == 0)
        {
            return string.Empty;
        }

        return text.Length <= 8 ? new string('•', text.Length) : $"{text[..3]}…{text[^4..]}";
    }
}
