namespace Eve.Domain.Contracts;

/// <summary>合同内容物的估价结果。</summary>
/// <param name="Total">市场总价。</param>
/// <param name="PricedItems">查到价的物品种数。</param>
/// <param name="MissingItems">缺价的物品种数。</param>
public readonly record struct ContractMarketValue(double Total, int PricedItems, int MissingItems);

/// <summary>合同判定的可信度状态。</summary>
public enum ContractValueStatus
{
    /// <summary>全部物品都有价，结论可信。</summary>
    Ok,

    /// <summary>合同里没有物品（运输合同，或物品还没拉取）。</summary>
    NoItems,

    /// <summary>有物品但一件都查不到价。</summary>
    NoPrice,

    /// <summary>部分物品缺价 —— 价差偏低，仅供参考。</summary>
    PartialPrice,
}

/// <summary>合同判定的纯计算。</summary>
/// <remarks>
/// 与 v1 的 <c>domain/contract_analysis.py</c> 逐条对齐。
/// **算术一律在这里，查询层只负责取数与拼装** —— 判据散到查询里就没人能证明它对了。
/// </remarks>
public static class ContractAnalysis
{
    /// <summary>计算合同内容物的市场总价。</summary>
    /// <param name="items">内容物：类型 ID 与数量。</param>
    /// <param name="priceMap">类型 ID → 单价；缺价的不在字典里。</param>
    /// <returns>总价、有价种数、缺价种数。</returns>
    /// <remarks>
    /// 单价缺失或 ≤ 0 一律算「缺价」，**不拿 0 参与累加** ——
    /// 用 0 累加会让合同看起来「白送」，用户会据此下单。
    /// 蓝图复制品按它自己的市价算（市价里已含可运行数），不再乘 runs。
    /// </remarks>
    public static ContractMarketValue MarketValue(
        IEnumerable<ContractItem> items,
        IReadOnlyDictionary<int, double> priceMap)
    {
        ArgumentNullException.ThrowIfNull(items);
        ArgumentNullException.ThrowIfNull(priceMap);

        double total = 0;
        var priced = 0;
        var missing = 0;

        foreach (var item in items)
        {
            if (!priceMap.TryGetValue(item.TypeId, out var unit) || unit <= 0)
            {
                missing++;
                continue;
            }

            total += unit * item.Quantity;
            priced++;
        }

        return new ContractMarketValue(total, priced, missing);
    }

    /// <summary>判定可信度状态。</summary>
    /// <param name="hasItems">合同是否有物品。</param>
    /// <param name="priced">有价种数。</param>
    /// <param name="missing">缺价种数。</param>
    /// <returns>四态之一。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static ContractValueStatus ValueStatus(bool hasItems, int priced, int missing)
    {
        if (!hasItems)
        {
            return ContractValueStatus.NoItems;
        }

        if (priced == 0)
        {
            return ContractValueStatus.NoPrice;
        }

        return missing > 0 ? ContractValueStatus.PartialPrice : ContractValueStatus.Ok;
    }

    /// <summary>计算价差与价差百分比。</summary>
    /// <param name="value">市值；null 表示算不出。</param>
    /// <param name="cost">成本（合同标价）；null 表示没有。</param>
    /// <returns>价差与百分比；任一为 null 或成本 ≤ 0 时百分比为 null。</returns>
    /// <remarks>
    /// **成本 ≤ 0 时百分比返回 null 而不是 0 或 +∞**：
    /// 零成本合同的「收益率」在数学上无定义，填一个数会误导用户。
    /// 纯函数，无副作用。
    /// </remarks>
    public static (double? Diff, double? Percent) PriceDiff(double? value, double? cost)
    {
        if (value is null || cost is null)
        {
            return (null, null);
        }

        var diff = value.Value - cost.Value;
        var percent = cost > 0 ? diff / cost.Value * 100.0 : (double?)null;
        return (diff, percent);
    }

    /// <summary>把可信度状态翻成界面文案。</summary>
    /// <param name="status">状态。</param>
    /// <returns>中文说明。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string StatusText(ContractValueStatus status) => status switch
    {
        ContractValueStatus.Ok => "完整",
        ContractValueStatus.NoItems => "无物品",
        ContractValueStatus.NoPrice => "无价格",
        ContractValueStatus.PartialPrice => "部分缺价",
        _ => "—",
    };
}

/// <summary>合同里的一件物品。</summary>
/// <param name="TypeId">类型 ID。</param>
/// <param name="Quantity">数量。</param>
/// <param name="IsBlueprintCopy">是否是蓝图复制品。</param>
public readonly record struct ContractItem(int TypeId, long Quantity, bool IsBlueprintCopy);

