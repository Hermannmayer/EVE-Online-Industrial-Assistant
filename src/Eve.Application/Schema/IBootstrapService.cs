namespace Eve.Application.Schema;

/// <summary>四大数据库内容就绪检测结果（对照 v1 init_check 六项硬门槛）。</summary>
public sealed record BootstrapReadiness(
    int NamedItemsCount,
    double MissingNameRatio,
    int MarketPricesCount,
    int BlueprintActivitiesCount,
    bool AllFilesPresent,
    IReadOnlyList<string> MissingAliases,
    int SolarSystemsCount = 0,
    int MarketGroupsCount = 0)
{
    /// <summary>item 表已填名称达标阈值（v1 ITEMS_NAMED_READY）。</summary>
    public const int ItemsNamedReadyThreshold = 50_000;

    /// <summary>item 表缺名比例上限（&lt; 5%）。</summary>
    public const double MaxMissingNameRatio = 0.05;

    /// <summary>blueprint_activities 记录数门槛（&gt; 1,000）。</summary>
    public const int MinBlueprintActivities = 1_000;

    /// <summary>六项硬门槛全部满足时返回 true。</summary>
    public bool IsReady =>
        AllFilesPresent
        && NamedItemsCount >= ItemsNamedReadyThreshold
        && MissingNameRatio < MaxMissingNameRatio
        && MarketPricesCount > 0
        && BlueprintActivitiesCount > MinBlueprintActivities
        && SolarSystemsCount > 0
        && MarketGroupsCount > 0;
}

/// <summary>初始化流水线单步状态。</summary>
public enum InitStepState
{
    Pending,
    Running,
    Completed,
    Failed,
    Skipped,
    Cancelled,
}

/// <summary>初始化流水线步骤元信息。</summary>
public sealed record InitStepDescriptor(
    string Key,
    string Name,
    bool NeedsNetwork,
    bool Critical,
    IReadOnlyList<string> DependsOn);

/// <summary>初始化流水线单步进度报告。</summary>
public sealed record InitStepProgress(
    string Key,
    InitStepState State,
    double Progress,
    string Message,
    TimeSpan? Elapsed = null);

/// <summary>单步数据完整性检测结果。</summary>
/// <param name="IsReady">该步骤是否达到就绪门槛。</param>
/// <param name="DetailMessage">带真实数据量与门槛说明的详情文案。</param>
public sealed record InitStepCheckResult(bool IsReady, string DetailMessage);

/// <summary>10 步 DAG 数据初始化流水线。</summary>
public interface IInitPipelineService
{
    /// <summary>全部 10 个步骤定义。</summary>
    IReadOnlyList<InitStepDescriptor> Steps { get; }

    /// <summary>检查四项核心数据就绪门槛。</summary>
    Task<BootstrapReadiness> CheckReadinessAsync(CancellationToken ct = default);

    /// <summary>检查各步骤当前是否已就绪。</summary>
    Task<IReadOnlyDictionary<string, bool>> CheckStepStatusAsync(CancellationToken ct = default);

    /// <summary>检查各步骤当前是否已就绪及真实数据量明细。</summary>
    Task<IReadOnlyDictionary<string, InitStepCheckResult>> CheckStepDetailsAsync(CancellationToken ct = default)
        => CheckStepStatusAsync(ct).ContinueWith(
            t => (IReadOnlyDictionary<string, InitStepCheckResult>)t.Result.ToDictionary(
                kv => kv.Key,
                kv => new InitStepCheckResult(kv.Value, kv.Value ? "已就绪" : "未就绪"),
                StringComparer.Ordinal),
            TaskScheduler.Default);

    /// <summary>按 DAG 依赖并发执行初始化步骤；所有 critical 步骤完成则返回 true。</summary>
    Task<bool> RunAsync(
        IReadOnlySet<string>? onlySteps = null,
        IProgress<InitStepProgress>? progress = null,
        CancellationToken ct = default);
}
