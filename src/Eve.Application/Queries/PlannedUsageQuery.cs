namespace Eve.Application.Queries;

/// <summary>某个物品类型被未完工计划占用的总量。</summary>
/// <param name="TypeId">物品类型 ID。</param>
/// <param name="PlannedUsage">规划占用：待启动/在产计划还需要这个物品的数量。</param>
public readonly record struct PlannedUsageRow(int TypeId, long PlannedUsage);

/// <summary>规划占用查询：把库存页的「规划占用 / 规划剩余 / 缺口」三列接上真数据。</summary>
public interface IPlannedUsageQuery
{
    /// <summary>取全部物品的规划占用。</summary>
    /// <returns>type_id → 占用数量；没有任何占用的物品不会出现在结果里。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyDictionary<int, long> GetPlannedUsage();
}
