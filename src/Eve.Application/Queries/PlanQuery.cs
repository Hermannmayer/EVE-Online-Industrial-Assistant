namespace Eve.Application.Queries;

/// <summary>生产计划列表的一行（只读投影）。</summary>
/// <param name="Id">计划 id。</param>
/// <param name="ProductTypeId">产出物类型 ID。</param>
/// <param name="ProductName">产出物名。</param>
/// <param name="BlueprintTypeId">蓝图类型 ID；未绑定时为 null。</param>
/// <param name="Runs">轮数。</param>
/// <param name="Parallels">并行数。</param>
/// <param name="MeLevel">ME 等级。</param>
/// <param name="TeLevel">TE 等级。</param>
/// <param name="Facility">设施。</param>
/// <param name="CharacterName">执行人物。</param>
/// <param name="Status">状态。</param>
/// <param name="Profit">单轮利润。</param>
/// <param name="MarketMargin">市场利润率。</param>
/// <param name="PersonalMargin">个人利润率。</param>
/// <param name="MaterialCost">材料成本。</param>
/// <param name="IskPerHour">每小时收益。</param>
/// <param name="DailyOutput">日产。</param>
/// <param name="CalculatedTime">计算出的生产时间（秒）。</param>
/// <param name="GroupNumber">分组号。</param>
/// <param name="SubLevel">子项层级。</param>
/// <param name="MaterialsReady">材料是否已备齐。</param>
/// <param name="Notes">备注。</param>
/// <param name="Activity">活动类型。</param>
/// <param name="CreatedAt">创建时间。</param>
public sealed record PlanListRow(
    long Id,
    int ProductTypeId,
    string? ProductName,
    int? BlueprintTypeId,
    int Runs,
    int Parallels,
    int MeLevel,
    int TeLevel,
    string? Facility,
    string? CharacterName,
    string? Status,
    double Profit,
    double MarketMargin,
    double PersonalMargin,
    double MaterialCost,
    double IskPerHour,
    double DailyOutput,
    double CalculatedTime,
    int GroupNumber,
    int SubLevel,
    bool MaterialsReady,
    string? Notes,
    string? Activity,
    string? CreatedAt);

/// <summary>生产计划查询。</summary>
public interface IPlanQuery
{
    /// <summary>取全部计划，按创建时间倒序、id 升序（与 v1 的列表排序一致）。</summary>
    /// <returns>计划行；没有数据时返回空集合而不是 null。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyList<PlanListRow> ListAll();
}
