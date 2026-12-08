namespace Eve.Application.Queries;

/// <summary>一个物品的研究成本。</summary>
/// <param name="TypeId">物品类型 id。</param>
/// <param name="Cost">研究成本；算不出（无蓝图 / 是原图）为 null。</param>
/// <param name="Activity">走的是哪种活动：copying 或 invention。</param>
/// <param name="Reason">算不出时的原因，给用户看的。</param>
public sealed record ResearchCostRow(
    int TypeId,
    double? Cost,
    string? Activity,
    string? Reason);

/// <summary>研究成本查询。</summary>
/// <remarks>
/// <para>
/// 规则（与 v1 一致）：
/// 物品自身是蓝图原图 → 无研究成本；
/// 没有制造蓝图 → 无研究成本；
/// 制造蓝图**不是**发明产物（T1）→ 拷贝成本；
/// 制造蓝图是发明产物（T2/T3）→ 发明成本。
/// </para>
/// <para>
/// **T1 与 T2/T3 的区别是这条查询的核心**：判断依据是「制造蓝图自己有没有
/// invention 活动」，不是看物品名或 metaGroup。按名字猜会把所有 T2 都算错。
/// </para>
/// </remarks>
public interface IResearchCostQuery
{
    /// <summary>批量算研究成本。</summary>
    /// <param name="typeIds">物品类型 id。</param>
    /// <param name="solarSystemId">设施所在星系（决定 SCI）；null 用默认（吉他）。</param>
    /// <returns>每个 id 一行，顺序与输入一致。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyList<ResearchCostRow> Compute(
        IEnumerable<int> typeIds,
        int? solarSystemId = null);
}
