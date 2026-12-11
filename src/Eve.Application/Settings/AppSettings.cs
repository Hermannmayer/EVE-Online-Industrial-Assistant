using System.Text.Json.Serialization;

namespace Eve.Application.Settings;

/// <summary>应用设置（少量、可读、可手改）。</summary>
/// <param name="EsiClientId">ESI 开发者应用的 client id。</param>
/// <param name="AiBaseUrl">AI 端点根地址（OpenAI 兼容）。</param>
/// <param name="AiModel">模型 id。</param>
/// <param name="AiApiKey">AI 的 API Key。</param>
/// <remarks>
/// <para>
/// 只放**非机密**的配置。client id 会出现在用户浏览器的授权 URL 里，本来就不是秘密，
/// 放明文文件没问题；而 refresh token 那种必须走加密存储，不能放这里。
/// </para>
/// <para>
/// 单独一个文件而不是塞进 table-layouts.json：布局是随时被写的（拖列宽就写），
/// 混在一起会让「改个 client id」和「拖一下列宽」互相覆盖。
/// </para>
/// </remarks>
/// <remarks>
/// <para>
/// **AI 的 API Key 目前也放在这里**，与 client id 同级的明文。
/// 这是有意的取舍：这个文件只在用户本机、权限与其他配置相同，
/// 而加密存储（DPAPI）会绑定当前 Windows 用户 —— 一旦用户换机器或重建配置文件，
/// 就得重新输入。v1 也是明文存 Key 的。
/// </para>
/// <para>
/// 若将来要求加密，把 <c>AiApiKey</c> 换成只存一个句柄、
/// 内容走 <c>ISecretProtector</c> 即可，调用方不用改（都只经过 AppSettings）。
/// </para>
/// </remarks>
public sealed record AppSettings(
    string? EsiClientId,
    string? AiBaseUrl = null,
    string? AiModel = null,
    string? AiApiKey = null,
    Eve.Application.Queries.PriceSettings? PriceSettings = null,
    long? DefaultMaterialHangarId = null,
    long? DefaultProductHangarId = null,
    int? DefaultPriceRegionId = null)
{
    /// <summary>默认设置：未配置任何东西。</summary>
    /// <remarks>用显式类型标注：<c>new(null)</c> 在 record 上会与拷贝构造函数二义。</remarks>
    public static AppSettings Empty { get; } = new AppSettings(EsiClientId: null);

    /// <summary>Price settings in force, falling back to the built-in default.</summary>
    /// <remarks>
    /// Null means "never configured", which is the state after a fresh install. Returning
    /// the default here rather than at every call site keeps the fallback in one place --
    /// the queries used to hardcode it, and that is exactly what made the setting
    /// unreachable.
    /// </remarks>
    [JsonIgnore]
    public Eve.Application.Queries.PriceSettings EffectivePriceSettings =>
        PriceSettings ?? Eve.Application.Queries.PriceSettings.Default;

    /// <summary>Global market region id (defaults to The Forge / Jita = 10000002).</summary>
    public int GlobalMarketRegionId { get; init; } = 10000002;

    /// <summary>Global price source key (<c>sell_min</c>, <c>buy_max</c>, <c>sell_5pct</c>, <c>buy_5pct</c>, <c>avg</c>).</summary>
    public string GlobalPriceSource { get; init; } = "sell_min";

    /// <summary>Global broker mode (defaults to <c>jita</c>).</summary>
    public string GlobalBrokerMode { get; init; } = "jita";

    /// <summary>Default sales tax rate (defaults to 0.036).</summary>
    public double DefaultSalesTaxRate { get; init; } = 0.036;

    /// <summary>Default broker fee rate (defaults to 0.03).</summary>
    public double DefaultBrokerFeeRate { get; init; } = 0.03;

    /// <summary>UI theme mode (<c>Dark</c> or <c>Light</c>).</summary>
    public string ThemeMode { get; init; } = "Dark";

    /// <summary>Active hangar id (defaults to 1).</summary>
    public long ActiveHangarId { get; init; } = 1;

    /// <summary>Whether to automatically back up user.db once per day on startup.</summary>
    public bool AutoDailyBackup { get; init; } = true;

    /// <summary>Selected trade hub region ids for global price refresh.</summary>
    public IReadOnlyList<int>? SelectedRegionIds { get; init; }

    /// <summary>Auto-update price interval in minutes.</summary>
    public int AutoUpdateIntervalMinutes { get; init; } = 30;

    /// <summary>AI 是否已配置完整（三项都有值）。</summary>
    /// <remarks>纯计算，无副作用。</remarks>
    [JsonIgnore]
    public bool IsAiConfigured =>
        !string.IsNullOrWhiteSpace(AiBaseUrl)
        && !string.IsNullOrWhiteSpace(AiModel)
        && !string.IsNullOrWhiteSpace(AiApiKey);
}

/// <summary>应用设置的读写口。</summary>
public interface IAppSettingsStore
{
    /// <summary>Raised after settings are persisted.</summary>
    event Action<AppSettings>? SettingsChanged;

    /// <summary>读取设置。</summary>
    /// <returns>设置；文件不存在或损坏时返回 <see cref="AppSettings.Empty"/>。</returns>
    /// <remarks>读取不应抛异常：配置坏了要能用默认值起来，否则程序打不开。</remarks>
    AppSettings Load();

    /// <summary>保存设置。</summary>
    /// <param name="settings">要保存的设置。</param>
    /// <remarks>副作用：写设置文件。</remarks>
    void Save(AppSettings settings);

    /// <summary>异步保存设置并通知订阅者。</summary>
    /// <param name="settings">要保存的设置。</param>
    /// <param name="ct">取消令牌。</param>
    /// <returns>表示异步保存操作的任务。</returns>
    Task SaveAsync(AppSettings settings, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        Save(settings);
        return Task.CompletedTask;
    }
}
