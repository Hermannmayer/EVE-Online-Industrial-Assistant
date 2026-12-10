using Eve.Application.Queries;

namespace Eve.Application.Queries;

/// <summary>估价结果里的一行。</summary>
/// <param name="Name">物品名（来自剪贴板）。</param>
/// <param name="TypeId">匹配到的类型 id；没匹配到时为 null。</param>
/// <param name="Quantity">数量。</param>
/// <param name="UnitPrice">单价；无行情时为 null。</param>
/// <param name="Total">小计；无行情时为 null。</param>
/// <param name="Reliable">卖价是否可信；无数据时为 null。</param>
public sealed record AppraisalLine(
    string Name,
    int? TypeId,
    long Quantity,
    double? UnitPrice,
    double? Total,
    bool? Reliable,
    double? BuyUnitPrice = null,
    double? BuyTotal = null,
    double? Volume = null,
    double? RefineTotal = null);

/// <summary>一次估价的汇总。</summary>
/// <param name="Lines">逐行结果。</param>
/// <param name="Matched">匹配到的物品种数。</param>
/// <param name="Unmatched">没匹配到的物品种数。</param>
/// <param name="Total">总额（只累加有价的）。</param>
/// <param name="UnreliableTotal">卖价不可信部分的金额。</param>
/// <param name="UnreliableCount">卖价不可信的物品种数。</param>
public sealed record AppraisalResult(
    IReadOnlyList<AppraisalLine> Lines,
    int Matched,
    int Unmatched,
    double Total,
    double UnreliableTotal,
    int UnreliableCount,
    double BuyTotal = 0,
    double Volume = 0,
    double RefineTotal = 0);

/// <summary>按物品名批量估价（估价页用）。</summary>
/// <remarks>
/// <para>
/// 与 AI 的 <c>analytics.appraise</c> 不同：那个按库存行估价（有机库上下文），
/// 这个按**用户粘贴的名字列表**估价（没有机库概念）。两者共用领域层的口径，
/// 但入口不同，所以是两个接口而不是一个。
/// </para>
/// </remarks>
/// <summary>Options for one appraisal run.</summary>
/// <param name="RefineYield">Refining yield (0-1) used for the refine column.</param>
/// <param name="ComputeRefine">Whether to compute the refine column at all.</param>
/// <remarks>
/// <para>
/// The yield is passed in rather than derived here: it needs the character's reprocessing
/// skills and the facility's rigs, both of which the presentation layer already assembles
/// for other panels. Recomputing it here would be a second implementation that drifts.
/// </para>
/// <para>
/// A yield of 0 means "do not compute": the refine column shows an em dash instead of
/// claiming every ore is worth nothing.
/// </para>
/// </remarks>
public sealed record AppraisalOptions(double RefineYield = 0, bool ComputeRefine = true);

public interface INameAppraisalQuery
{
    /// <summary>按名字估价。</summary>
    /// <param name="items">名字与数量。</param>
    /// <param name="regionId">星域 id。</param>
    /// <returns>估价结果。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    AppraisalResult Appraise(
        IEnumerable<(string Name, long Quantity)> items,
        int regionId,
        AppraisalOptions? options = null);
}
