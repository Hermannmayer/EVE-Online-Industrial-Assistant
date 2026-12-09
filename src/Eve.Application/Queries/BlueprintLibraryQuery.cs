namespace Eve.Application.Queries;

/// <summary>蓝图库列表的一行：14 列所需的全部字段。</summary>
/// <param name="Id">user_blueprints 主键。</param>
/// <param name="BlueprintTypeId">蓝图类型 ID。</param>
/// <param name="Name">蓝图在 ref.item 里的中文名（查不到时回退英文名）。</param>
/// <param name="IsBpo">是否原图。</param>
/// <param name="MeLevel">材料等级。</param>
/// <param name="TeLevel">时间等级。</param>
/// <param name="ProductTypeId">产物类型 ID。</param>
/// <param name="ProductName">产物名。</param>
/// <param name="CraftTimeSeconds">单轮制造时间；未知为 null。</param>
/// <param name="RunsLeft">剩余流程数（表里的 <c>runs</c> 列）。</param>
/// <param name="MaterialCost">材料成本；算不出为 null。**P5 接入，当前恒为 null**。</param>
/// <param name="Revenue">销售收入；缺价为 null。**P5 接入，当前恒为 null**。</param>
/// <param name="ProfitPerRun">每流程利润；算不出为 null。**P5 接入，当前恒为 null**。</param>
/// <param name="MarginPercent">利润率（百分数）；算不出为 null。**P5 接入，当前恒为 null**。</param>
/// <param name="Status">状态文本；由工艺链推导，**当前留空**。</param>
/// <param name="BlueprintCost">蓝图成本（表里的 <c>cost_per_run</c>）；未记录为 null。</param>
/// <param name="HangarName">所在机库。</param>
public sealed record BlueprintRow(
    long Id,
    int BlueprintTypeId,
    string? Name,
    bool IsBpo,
    int MeLevel,
    int TeLevel,
    int? ProductTypeId,
    string? ProductName,
    double? CraftTimeSeconds,
    int RunsLeft,
    double? MaterialCost,
    double? Revenue,
    double? ProfitPerRun,
    double? MarginPercent,
    string? Status,
    double? BlueprintCost,
    string? HangarName,
    int HangarId = 0,
    int TechLevel = 0,
    bool IsReaction = false);

/// <summary>蓝图库查询。</summary>
public interface IBlueprintLibraryQuery
{
    /// <summary>取全部蓝图。</summary>
    /// <returns>蓝图行；没有数据时返回空集合。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyList<BlueprintRow> ListAll();
}
