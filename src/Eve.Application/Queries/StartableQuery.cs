using Eve.Domain.Analytics;

namespace Eve.Application.Queries;

/// <summary>库存 → 可开工蓝图反查。</summary>
public interface IStartableQuery
{
    /// <summary>按现有库存反查能开工哪些蓝图。</summary>
    /// <param name="stock">机库存量（type_id → 数量）。</param>
    /// <param name="limit">最多返回条数。</param>
    /// <param name="activity">活动类型。</param>
    /// <returns>可开工榜单，按可开工次数降序。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyList<StartableRow> FindStartable(
        IReadOnlyDictionary<int, long> stock,
        int limit = 30,
        string activity = "manufacturing");
}
