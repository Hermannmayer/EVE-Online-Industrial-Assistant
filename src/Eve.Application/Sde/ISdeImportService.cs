namespace Eve.Application.Sde;

/// <summary>一次 SDE 导入各步骤的结果。</summary>
/// <param name="Items">物品条数。</param>
/// <param name="BlueprintProducts">蓝图产物行数。</param>
/// <param name="BlueprintMaterials">蓝图材料行数。</param>
/// <param name="BlueprintActivities">蓝图活动行数。</param>
/// <param name="Stations">空间站条数。</param>
/// <param name="Regions">区域数。</param>
/// <param name="Constellations">星座数。</param>
/// <param name="Systems">星系数。</param>
/// <param name="ReprocessingMaterials">回收配方行数（typeMaterials.yaml）。</param>
/// <param name="ReprocessingItems">有回收配方的物品数。</param>
/// <param name="MarketGroups">市场分组行数（marketGroups.yaml → ref.market_tree）。</param>
/// <param name="MarketGroupsNamed">其中有名字的市场分组数。</param>
/// <param name="ItemsWithMarketGroupName">回填后有市场分组名的物品行数。</param>
/// <remarks>
/// <para>
/// 回收配方单独报「行数」与「物品数」两个数字：行数对而物品数不对，
/// 说明有物品的材料列表被读错（例如某条目解析成 0 行），只报行数会掩盖这个差别。
/// </para>
/// <para>
/// 市场分组同样拆成三个数字。**「行数不为 0 而命名数为 0」是必须能被看见的失败形态**：
/// 市场分组的名字在 SDE 里叫 <c>nameID</c> 而不是 <c>name</c>，读错字段时
/// 行照样全写进去、名字全空、不报任何错 —— 只报总行数会把它当成成功。
/// </para>
/// </remarks>
public sealed record SdeImportSummary(
    int Items,
    int BlueprintProducts,
    int BlueprintMaterials,
    int BlueprintActivities,
    int Stations,
    int Regions,
    int Constellations,
    int Systems,
    int ReprocessingMaterials,
    int ReprocessingItems,
    int MarketGroups,
    int MarketGroupsNamed,
    int ItemsWithMarketGroupName);

/// <summary>SDE 当前状态。</summary>
/// <param name="IsDownloaded">压缩包是否已在本地。</param>
/// <param name="Bytes">压缩包字节数。</param>
/// <param name="IsExtracted">是否已解压完成。</param>
/// <param name="ExtractedAt">解压完成时间。</param>
/// <param name="ZipPath">压缩包路径。</param>
public sealed record SdeState(
    bool IsDownloaded,
    long Bytes,
    bool IsExtracted,
    DateTimeOffset? ExtractedAt,
    string ZipPath);

/// <summary>把 SDE 数据导入本地库。</summary>
/// <remarks>
/// <para>
/// 四条导入（物品 / 蓝图 / 空间站 / 地图）各自独立：**一条失败不该让其余三条白做**。
/// 所以返回的摘要里每项单独计数，失败的项记 0，由调用方显示哪一步没成。
/// </para>
/// <para>
/// 下载 112 MB 需要几分钟，解压与导入各要十几秒 —— 这些都必须走异步 + 进度回调，
/// 否则界面会卡住，用户以为程序死了。
/// </para>
/// </remarks>
public interface ISdeImportService
{
    /// <summary>查询当前状态。不触发任何下载。</summary>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>状态。</returns>
    /// <remarks>纯读取，无副作用。</remarks>
    Task<SdeState> GetStateAsync(CancellationToken cancellationToken = default);

    /// <summary>确保 SDE 已下载解压，然后把四类数据全部导入。</summary>
    /// <param name="progress">进度（0–1）。</param>
    /// <param name="status">阶段说明，给用户看「现在在做什么」。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>各步骤结果。</returns>
    /// <remarks>副作用：下载、解压、写 ref / bp 两库。</remarks>
    Task<SdeImportSummary> ImportAllAsync(
        IProgress<double>? progress = null,
        IProgress<string>? status = null,
        CancellationToken cancellationToken = default);
}
