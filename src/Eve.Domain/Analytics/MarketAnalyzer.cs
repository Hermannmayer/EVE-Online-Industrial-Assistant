namespace Eve.Domain.Analytics;

/// <summary>一条历史行情（来自 <c>mkt.price_history</c>）。</summary>
/// <param name="Average">当日平均价；null 或 0 表示缺数据。</param>
/// <param name="Volume">当日成交量。</param>
/// <param name="OrderCount">当日订单数。</param>
public readonly record struct PriceHistoryPoint(double? Average, long Volume, long OrderCount);

/// <summary>市场分析结论：趋势 / 波动 / 流动性 / 竞争度。</summary>
/// <param name="Ok">数据是否足够判断。</param>
/// <param name="Reason">不足以判断时的原因。</param>
/// <param name="Points">实际参与计算的天数。</param>
/// <param name="LastPrice">最新价。</param>
/// <param name="AveragePrice">区间均价。</param>
/// <param name="ChangePercent">区间涨跌幅（百分数）。</param>
/// <param name="TrendLabel">趋势档位：上行 / 横盘 / 下行。</param>
/// <param name="SlopePercentPerDay">最小二乘斜率换算成「每天百分比」。</param>
/// <param name="VolatilityPercent">日收益标准差（百分数）。</param>
/// <param name="VolatilityLabel">波动档位：平稳 / 正常 / 剧烈。</param>
/// <param name="AverageVolume">日均成交量。</param>
/// <param name="LiquidityLabel">流动性档位：差 / 一般 / 好。</param>
/// <param name="Competition">挂单量 ÷ 日均成交（倍）；无挂单量时为 null。</param>
/// <param name="Verdict">一句话结论，给模型与面板共用。</param>
public sealed record MarketAnalysis(
    bool Ok,
    string? Reason,
    int Points,
    double LastPrice,
    double AveragePrice,
    double ChangePercent,
    string TrendLabel,
    double SlopePercentPerDay,
    double VolatilityPercent,
    string VolatilityLabel,
    double AverageVolume,
    string LiquidityLabel,
    double? Competition,
    string Verdict);

/// <summary>把逐日行情压成「趋势 / 波动 / 流动性 / 竞争度」四组结论。</summary>
/// <remarks>
/// <para>
/// 单独成模块的理由（照抄 v1）：这些口径（斜率用最小二乘、波动率用日收益标准差、
/// 流动性分档）后面会被对话、面板、异动榜多处复用，散在 SQL 里迟早分叉。
/// </para>
/// <para>
/// **纯函数**：不查库、不碰 UI，取值与分档都由调用方传入。
/// </para>
/// </remarks>
public static class MarketAnalyzer
{
    /// <summary>日均成交量「差」的上界（件/天）。</summary>
    public const double LiquidityLow = 20.0;

    /// <summary>日均成交量「好」的下界（件/天）。</summary>
    public const double LiquidityHigh = 500.0;

    /// <summary>日波动率「平稳」的上界（百分比）。</summary>
    public const double VolatilityCalm = 2.0;

    /// <summary>日波动率「剧烈」的下界（百分比）。</summary>
    public const double VolatilityWild = 8.0;

    /// <summary>趋势判定阈值：每天涨跌幅在此以内算横盘。</summary>
    public const double TrendFlatThresholdPercent = 0.3;

    /// <summary>按每天涨跌幅给趋势定档。</summary>
    /// <param name="slopePercentPerDay">每天涨跌幅（百分数）。</param>
    /// <returns>「上行」「横盘」「下行」之一。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string TrendLabel(double slopePercentPerDay)
    {
        if (slopePercentPerDay > TrendFlatThresholdPercent)
        {
            return "上行";
        }

        return slopePercentPerDay < -TrendFlatThresholdPercent ? "下行" : "横盘";
    }

    /// <summary>按日均成交量给流动性定档。</summary>
    /// <param name="averageVolume">日均成交量。</param>
    /// <returns>「差」「一般」「好」之一。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string LiquidityLabel(double averageVolume)
    {
        if (averageVolume < LiquidityLow)
        {
            return "差";
        }

        return averageVolume >= LiquidityHigh ? "好" : "一般";
    }

    /// <summary>最小二乘斜率（每日价格变化量）。</summary>
    /// <param name="points">按日期升序的价格序列。</param>
    /// <returns>斜率；点数不足 2 或分母为 0 时返回 0。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    private static double Slope(IReadOnlyList<double> points)
    {
        var n = points.Count;
        if (n < 2)
        {
            return 0.0;
        }

        var meanX = (n - 1) / 2.0;
        var meanY = points.Average();

        double numerator = 0;
        double denominator = 0;
        for (var x = 0; x < n; x++)
        {
            var dx = x - meanX;
            numerator += dx * (points[x] - meanY);
            denominator += dx * dx;
        }

        return denominator <= 0 ? 0.0 : numerator / denominator;
    }

    /// <summary>分析一组按日期升序的历史行。</summary>
    /// <param name="rows">历史行，按日期升序。</param>
    /// <param name="orderVolume">当前挂单量；null 表示不算竞争度。</param>
    /// <param name="days">最多取最近多少天。</param>
    /// <returns>分析结论。</returns>
    /// <remarks>
    /// 「历史不足 3 天」返回不可判断而不是硬算：2 天的斜率没有统计意义，
    /// 给用户一个「上行」会把噪声当趋势。纯函数，无副作用。
    /// </remarks>
    public static MarketAnalysis Analyze(
        IEnumerable<PriceHistoryPoint> rows,
        double? orderVolume = null,
        int days = 30)
    {
        ArgumentNullException.ThrowIfNull(rows);

        var usable = rows
            .Where(row => row.Average is > 0)
            .TakeLast(Math.Max(2, days))
            .ToList();

        if (usable.Count < 3)
        {
            return new MarketAnalysis(
                Ok: false,
                Reason: "历史不足 3 天，无法判断趋势",
                Points: usable.Count,
                LastPrice: 0,
                AveragePrice: 0,
                ChangePercent: 0,
                TrendLabel: "横盘",
                SlopePercentPerDay: 0,
                VolatilityPercent: 0,
                VolatilityLabel: "平稳",
                AverageVolume: 0,
                LiquidityLabel: "差",
                Competition: null,
                Verdict: "历史不足 3 天，无法判断趋势");
        }

        var prices = usable.Select(row => row.Average!.Value).ToList();
        var volumes = usable.Select(row => (double)row.Volume).ToList();

        var averagePrice = prices.Average();
        var lastPrice = prices[^1];
        var firstPrice = prices[0];
        var changePercent = firstPrice == 0 ? 0.0 : (lastPrice / firstPrice - 1.0) * 100.0;

        var slope = Slope(prices);
        var slopePercent = averagePrice == 0 ? 0.0 : slope / averagePrice * 100.0;

        // 日收益标准差：少于 2 个收益值时按 0（单点无从谈波动）。
        var returns = new List<double>(prices.Count);
        for (var i = 1; i < prices.Count; i++)
        {
            if (prices[i - 1] != 0)
            {
                returns.Add((prices[i] / prices[i - 1] - 1.0) * 100.0);
            }
        }

        var volatility = returns.Count >= 2 ? StandardDeviation(returns) : 0.0;

        var averageVolume = volumes.Average();
        var competition = orderVolume is > 0 && averageVolume > 0
            ? orderVolume.Value / averageVolume
            : (double?)null;

        var trend = TrendLabel(slopePercent);
        var liquidity = LiquidityLabel(averageVolume);
        var volatilityLabel = volatility >= VolatilityWild
            ? "剧烈"
            : volatility >= VolatilityCalm ? "正常" : "平稳";

        var notes = new List<string>
        {
            $"近 {usable.Count} 天{trend}",
            $"波动{volatilityLabel}",
            $"流动性{liquidity}",
        };
        if (competition is not null)
        {
            notes.Add($"挂单是日成交的 {competition.Value:0.0} 倍");
        }

        return new MarketAnalysis(
            Ok: true,
            Reason: null,
            Points: usable.Count,
            LastPrice: Math.Round(lastPrice, 2),
            AveragePrice: Math.Round(averagePrice, 2),
            ChangePercent: Math.Round(changePercent, 2),
            TrendLabel: trend,
            SlopePercentPerDay: Math.Round(double.IsNaN(slopePercent) ? 0.0 : slopePercent, 3),
            VolatilityPercent: Math.Round(double.IsNaN(volatility) ? 0.0 : volatility, 2),
            VolatilityLabel: volatilityLabel,
            AverageVolume: Math.Round(averageVolume, 1),
            LiquidityLabel: liquidity,
            Competition: competition is null ? null : Math.Round(competition.Value, 2),
            Verdict: string.Join("；", notes));
    }

    /// <summary>总体标准差（与 Python 的 <c>statistics.pstdev</c> 一致：除以 N 而非 N−1）。</summary>
    /// <param name="values">样本。</param>
    /// <returns>标准差；样本为空时返回 0。</returns>
    /// <remarks>
    /// **除以 N 不是 N−1**：v1 用的是 <c>pstdev</c>（总体标准差）。
    /// 用样本标准差会让数值系统性偏大，而分档阈值是按总体标准差定标的。
    /// 纯函数，无副作用。
    /// </remarks>
    public static double StandardDeviation(IReadOnlyList<double> values)
    {
        ArgumentNullException.ThrowIfNull(values);
        if (values.Count == 0)
        {
            return 0.0;
        }

        var mean = values.Average();
        var sum = values.Sum(value => (value - mean) * (value - mean));
        return Math.Sqrt(sum / values.Count);
    }
}
