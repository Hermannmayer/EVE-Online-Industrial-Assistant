namespace Eve.Domain.Sde;

/// <summary>SDE（静态数据导出）的下载与缓存状态。</summary>
/// <param name="IsReady">是否已就绪可读。</param>
/// <param name="ZipPath">sde.zip 的本地路径。</param>
/// <param name="ZipBytes">文件字节数；缺失时为 0。</param>
/// <param name="ExtractedAt">解压完成时间；未解压时为 null。</param>
/// <param name="Reason">未就绪时的原因。</param>
public sealed record SdeStatus(
    bool IsReady,
    string ZipPath,
    long ZipBytes,
    DateTimeOffset? ExtractedAt,
    string? Reason);

/// <summary>SDE 的下载与解压。</summary>
/// <remarks>
/// <para>
/// 契约要点（每条对应一类会让人白等半天的失败）：
/// </para>
/// <list type="bullet">
/// <item><description>**先下到 .part 再改名**：112 MB 的下载中断后，
/// 一个半截的 sde.zip 会被后续代码当成完整文件，解压时报一个莫名其妙的
/// 「central directory not found」。</description></item>
/// <item><description>**解压完成标记最后写**：只按「文件存在」判定会让
/// 「提取到一半被杀」的残留被当成完整缓存，后续导入缺物品/蓝图数据，
/// 表现为数据不完整而不是明确失败，极难排查。</description></item>
/// <item><description>**支持 Range 续传**：112 MB 断一次要从头开始，
/// 在慢网络上几乎等于永远下不完。</description></item>
/// </list>
/// </remarks>
public interface ISdeDownloader
{
    /// <summary>查询当前缓存状态。**不触发下载**。</summary>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>缓存状态。</returns>
    /// <remarks>纯读取，无副作用。</remarks>
    Task<SdeStatus> GetStatusAsync(CancellationToken cancellationToken = default);

    /// <summary>确保 SDE 已下载并解压，返回解压目录。</summary>
    /// <param name="progress">进度回调（0–1）；可选。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>解压后的根目录。</returns>
    /// <remarks>副作用：下载、解压、写标记文件。已就绪时直接返回。</remarks>
    Task<string> EnsureAsync(
        IProgress<double>? progress = null,
        CancellationToken cancellationToken = default);
}

/// <summary>SDE 里的一件物品。</summary>
/// <param name="TypeId">类型 id。</param>
/// <param name="EnName">英文名。</param>
/// <param name="ZhName">中文名；缺失时为 null。</param>
/// <param name="GroupId">所属分组 id。</param>
/// <param name="MarketGroupId">所属市场分组 id。</param>
/// <param name="Published">是否已发布（false 的多为废弃或不投放物品）。</param>
public sealed record SdeItem(
    int TypeId,
    string? EnName,
    string? ZhName,
    int? GroupId,
    int? MarketGroupId,
    bool Published);

/// <summary>SDE 数据的读取。</summary>
public interface ISdeSource
{
    /// <summary>是否已有可读的 SDE。</summary>
    /// <returns>是否就绪。</returns>
    /// <remarks>纯读取，无副作用。</remarks>
    bool IsAvailable { get; }

    /// <summary>读出全部物品。</summary>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>物品列表。</returns>
    /// <remarks>纯读取，无副作用。</remarks>
    Task<IReadOnlyList<SdeItem>> ReadItemsAsync(CancellationToken cancellationToken = default);
}
