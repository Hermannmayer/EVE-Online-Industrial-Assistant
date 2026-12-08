namespace Eve.Application.Queries;

/// <summary>传导链上的一行。</summary>
/// <param name="Level">层级，1 = 直接材料。</param>
/// <param name="ParentTypeId">父项类型 id。</param>
/// <param name="TypeId">该材料类型 id。</param>
/// <param name="Name">名字。</param>
/// <param name="Quantity">在父项蓝图里的**原始用量**（未含 ME 损耗）。</param>
/// <param name="Price">单价；无行情为 null。</param>
/// <param name="CostShare">在父项材料成本里的占比；缺价为 null。</param>
/// <param name="Change30">30 天涨跌百分比。</param>
/// <param name="Change90">90 天涨跌百分比。</param>
/// <param name="Change180">180 天涨跌百分比。</param>
/// <param name="NotCaughtUp">未跟涨度：父项 30 天涨幅 − Σ(占比×子项涨幅)。</param>
/// <param name="Occurs">在整棵树里出现几次（DAG 去重后）。</param>
public sealed record MarketChainRow(
    int Level,
    int ParentTypeId,
    int TypeId,
    string Name,
    double? Quantity,
    double? Price,
    double? CostShare,
    double? Change30,
    double? Change90,
    double? Change180,
    double? NotCaughtUp,
    int Occurs);

/// <summary>BOM 传导链查询。</summary>
/// <remarks>
/// <para>
/// 把某个产物的 BOM 逐级展开，给出每级材料的用量、成本占比、30/90/180 天涨跌，
/// 以及<strong>未跟涨度</strong>——父项涨了而子项没跟上多少。
/// </para>
/// <para>
/// **未跟涨度是这个功能唯一不可替代的产出**：它回答「原料还没涨，现在做还来得及」。
/// 只看涨跌是看不出这个结论的，必须把父项涨幅按成本占比分摊到子项再相减。
/// </para>
/// <para>
/// 缺值一律 null 而不是 0：0 会让人以为「没涨」，而实际是「没有历史数据」。
/// 占比缺一个子项的价格就整组给 null——按已知部分算占比会让剩下的项凭空变大。
/// </para>
/// </remarks>
public interface IMarketChainQuery
{
    /// <summary>展开传导链。</summary>
    /// <param name="typeId">根产物类型 id。</param>
    /// <param name="depth">展开几层（≥1）。</param>
    /// <param name="regionId">取价星域。</param>
    /// <returns>按层级与出现顺序排列的行；无 BOM 时返回空集合。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyList<MarketChainRow> Build(int typeId, int depth = 2, int regionId = 10000002);
}
