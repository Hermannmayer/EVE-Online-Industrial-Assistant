// AI 指标层：盘点估值 / 可开工次数 / 投资打分，v1 domain/ai_metrics.py 的纯函数移植，不碰数据库与 UI。

using System.Globalization;
using Eve.Domain.Research;

namespace Eve.Domain.Analytics;

/// <summary>
/// AI 指标层（v1 <c>domain/ai_metrics.py</c>）：盘点估值、可开工次数、投资打分。
/// 全部是纯函数与不可变数据载体 —— 不碰数据库、不碰 UI、不读时钟、不写日志。
/// </summary>
/// <remarks>
/// 三条口径不变量（v1 <c>tests/test_ai_metrics.py</c> 逐条守着，这里继续守）：
/// <list type="number">
/// <item>
/// <description>
/// **不可信行不进合计**：<see cref="AppraisalRow.Reliable"/> 为 false 的行只计入
/// <see cref="AppraisalResult.UnreliableTotal"/>，不进 <see cref="AppraisalResult.MarketTotal"/>；
/// 而为 null（未判定）的行**照常计入** —— 只有明确立不住才剔除。
/// </description>
/// </item>
/// <item>
/// <description>
/// **没有数据就是 null，不是 0**：金额类字段一律用 <see cref="Nullable{T}"/> 传播缺失；
/// 任一侧成交数据缺失时 <see cref="IsDeadMoney"/> 返回 false、<see cref="Competitiveness"/> 返回 null。
/// </description>
/// </item>
/// <item>
/// <description>
/// **除零回默认值，不抛异常**：空盘点的 <see cref="AppraisalResult.DeadMoneyShare"/> 是 0，
/// 日成交量为 0 的竞争度是 null，没有材料需求的可开工次数是 0（**不表示无限次**）。
/// </description>
/// </item>
/// </list>
/// 已知的**非有限值**差异：NaN / ±∞ 不在真实数据路径上（SQLite 的 REAL 列不存 NaN，<c>quantity</c> 是整数），
/// C# 侧按 .NET 语义处理 —— 金额显示为 <c>NaN</c> / <c>InfinityT</c>（Python 是 <c>nan</c> / <c>infT</c>），
/// NaN 在分类排序里的落点也与 Python 不同；其余数值、边界与取整方式逐位对齐 v1。
/// </remarks>
public static class AiMetrics
{
    // ── 死钱阈值（v1 DEAD_DAY_VOLUME / DEAD_SELL_VOLUME）──

    /// <summary>日成交量低于该值即视为「没有成交」（v1 <c>DEAD_DAY_VOLUME = 1.0</c>）。</summary>
    public const double DeadDayVolume = 1.0;

    /// <summary>卖侧挂单量低于该值即视为「没人挂着卖」（v1 <c>DEAD_SELL_VOLUME = 50.0</c>）。</summary>
    public const double DeadSellVolume = 50.0;

    // ── 投资判定取值（v1 VERDICT_*，同时是 JSON 契约里的字符串）──

    /// <summary>建仓（v1 <c>VERDICT_BUILD = "build"</c>）。</summary>
    public const string VerdictBuild = "build";

    /// <summary>持有（v1 <c>VERDICT_HOLD = "hold"</c>）。</summary>
    public const string VerdictHold = "hold";

    /// <summary>清仓（v1 <c>VERDICT_DUMP = "dump"</c>）。</summary>
    public const string VerdictDump = "dump";

    // ── 摘要条配色语义（v1 的 QML 直接按字符串比对 tone === "warn"，v2 视图沿用同一取值）──

    /// <summary>中性配色，不告警。</summary>
    public const string ToneNeutral = "neutral";

    /// <summary>告警配色。</summary>
    public const string ToneWarn = "warn";

    // ── 投资打分阈值（v1 CROWDED_ORDER_RATIO / BUILD_*）──

    /// <summary>挂单量达到日成交量的该倍数即判「过度拥挤」→ 清仓（v1 <c>CROWDED_ORDER_RATIO = 10.0</c>）。</summary>
    public const double CrowdedOrderRatio = 10.0;

    /// <summary>建仓的利润率门槛，0.15 = 15%（v1 <c>BUILD_MIN_MARGIN = 0.15</c>）。</summary>
    public const double BuildMinMargin = 0.15;

    /// <summary>建仓的日成交量门槛（v1 <c>BUILD_MIN_DAY_VOLUME = 20.0</c>）。</summary>
    public const double BuildMinDayVolume = 20.0;

    /// <summary>建仓的挂单/日成交倍数上限（v1 <c>BUILD_MAX_ORDER_RATIO = 5.0</c>）。</summary>
    public const double BuildMaxOrderRatio = 5.0;

    /// <summary>「日成交量仅 N，卖不掉」的判定线（v1 里是内联字面量 5.0，没有命名常量）。</summary>
    private const double IlliquidDayVolume = 5.0;

    // ── ISK 单位表（v1 _isk 的 (单位, 量级)，顺序即优先级 T → B → M → K）──

    private const double Tera = 1e12;

    private const double Giga = 1e9;

    private const double Mega = 1e6;

    private const double Kilo = 1e3;

    /// <summary>分类为空时归入的兜底分类名（v1 <c>row.category or "其他"</c>）。</summary>
    private const string OtherCategory = "其他";

    /// <summary>
    /// 两侧成交数据都低于阈值时为死钱。
    /// </summary>
    /// <param name="dayVolume">日成交量；null 表示缺数据。</param>
    /// <param name="sellVolume">卖侧挂单量；null 表示缺数据。</param>
    /// <param name="maxDayVolume">日成交量阈值，默认 <see cref="DeadDayVolume"/>。</param>
    /// <param name="maxSellVolume">卖侧挂单量阈值，默认 <see cref="DeadSellVolume"/>。</param>
    /// <returns>两侧都**严格小于**各自阈值时返回 true；任一侧为 null 一律返回 false。</returns>
    /// <remarks>
    /// 缺数据不等于死亡，所以 null 不参与判定，也不拿 0 顶替（0 &lt; 阈值会被误判成死钱）。
    /// 恰好等于阈值算「活着」。副作用：无。
    /// </remarks>
    public static bool IsDeadMoney(
        double? dayVolume,
        double? sellVolume,
        double maxDayVolume = DeadDayVolume,
        double maxSellVolume = DeadSellVolume)
    {
        if (dayVolume is null || sellVolume is null)
        {
            return false;
        }

        return dayVolume.Value < maxDayVolume && sellVolume.Value < maxSellVolume;
    }

    /// <summary>
    /// 汇总总估值、不可信剔除额、分类占比、死钱与成本倒挂条数。
    /// </summary>
    /// <param name="rows">库存行，顺序即累加顺序（浮点加法的结果依赖顺序，这里不重排）。只枚举一次。</param>
    /// <returns>盘点结果；空输入返回全 0 的结果，不抛异常。</returns>
    /// <remarks>
    /// 无卖价的行既不计入 <see cref="AppraisalResult.MarketTotal"/>，也不计入
    /// <see cref="AppraisalResult.UnreliableTotal"/>，只累计 <see cref="AppraisalResult.NoPriceCount"/>。
    /// 成本倒挂只要求成本价与卖价都有值且成本 &gt; 卖价，与卖价可不可信**无关**。
    /// 副作用：无。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="rows"/> 为 null（v1 对 None 抛 TypeError，同样不返回空结果）。</exception>
    public static AppraisalResult Appraise(IEnumerable<AppraisalRow> rows)
    {
        ArgumentNullException.ThrowIfNull(rows);

        var items = rows.ToList();

        var total = 0.0;
        var unreliableTotal = 0.0;
        var unreliableCount = 0;
        var deadTotal = 0.0;
        var inversion = 0;
        var noPrice = 0;

        foreach (var row in items)
        {
            var amount = row.MarketTotal;
            if (amount is null)
            {
                noPrice++;
            }
            else if (row.Reliable is false)
            {
                unreliableCount++;
                unreliableTotal += amount.Value;
            }
            else
            {
                total += amount.Value;
                if (IsDeadMoney(row.DayVolume, row.SellVolume))
                {
                    deadTotal += amount.Value;
                }
            }

            if (row.CostPrice is not null
                && row.UnitPrice is not null
                && row.CostPrice.Value > row.UnitPrice.Value)
            {
                inversion++;
            }
        }

        return new AppraisalResult(
            MarketTotal: total,
            UnreliableTotal: unreliableTotal,
            UnreliableCount: unreliableCount,
            ByCategory: Shares(items, total),
            DeadMoneyTotal: deadTotal,
            DeadMoneyShare: total != 0.0 ? deadTotal / total : 0.0,
            CostInversionCount: inversion,
            ItemCount: items.Count,
            NoPriceCount: noPrice);
    }

    /// <summary>按 ME 折算单次材料用量。</summary>
    /// <param name="perRun">ME 折算前的原始用量。</param>
    /// <param name="meLevel">材料效率等级（0–10），越界按边界钳制，不抛异常。</param>
    /// <returns>折算后的用量；<paramref name="perRun"/> ≤ 0 时返回 0。</returns>
    /// <remarks>
    /// 结果 = ceil(base × (100 − ME) / 100) 且至少为 1 —— ME 10 也不会把 1 个减成 0。
    /// 与 <see cref="ResearchValue.ApplyMe"/> 是**同一个公式**：v1 里 <c>domain/research_value.py</c>
    /// 就是 <c>from domain.ai_metrics import apply_me</c>（方向是「科研价值 → AI 度量」）；
    /// v2 里 ResearchValue 先落地，于是这里反向复用它，不另写第二份实现（两处各写一份迟早漂移，
    /// 而且 int32 溢出那个坑 v1 对拍时抓到过一次）。副作用：无。
    /// </remarks>
    public static int ApplyMe(int perRun, int meLevel) => ResearchValue.ApplyMe(perRun, meLevel);

    /// <summary>按 ME 折算单次材料用量 —— v1 <c>applied_quantity</c> 的别名，行为与 <see cref="ApplyMe"/> 完全一致。</summary>
    /// <param name="perRun">ME 折算前的原始用量。</param>
    /// <param name="meLevel">材料效率等级（0–10），越界按边界钳制。</param>
    /// <returns>折算后的用量；<paramref name="perRun"/> ≤ 0 时返回 0。</returns>
    /// <remarks>保留别名是为了让调用点读起来贴近语义（「实际要用多少」），副作用：无。</remarks>
    public static int AppliedQuantity(int perRun, int meLevel) => ApplyMe(perRun, meLevel);

    /// <summary>库存可支撑的运行次数。</summary>
    /// <param name="stock">库存快照 <c>{type_id: 数量}</c>；缺某个材料等同该材料数量 0。</param>
    /// <param name="needs">单次运行的材料需求；只枚举一次。</param>
    /// <param name="meLevel">材料效率等级，参与 <see cref="ApplyMe"/> 折算。</param>
    /// <returns>
    /// 各材料 floor(库存 ÷ 单次折算用量) 的最小值；任一材料不足一次即为 0，
    /// 没有可用需求（空清单或用量全是 ≤ 0）时也是 0。
    /// </returns>
    /// <remarks>
    /// 返回 0 **不表示无限次** —— 研究类蓝图没有材料需求，v1 明确用 0 表示「算不出来」。
    /// 负库存按 0 处理（v1 的 <c>max(0, …)</c>）。副作用：无。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="stock"/> 或 <paramref name="needs"/> 为 null。</exception>
    public static int RunsPossible(
        IReadOnlyDictionary<int, int> stock,
        IEnumerable<MaterialNeed> needs,
        int meLevel = 0)
    {
        ArgumentNullException.ThrowIfNull(stock);
        ArgumentNullException.ThrowIfNull(needs);

        int? best = null;
        foreach (var need in needs)
        {
            var perRun = ApplyMe(need.PerRun, meLevel);
            if (perRun <= 0)
            {
                continue;
            }

            var have = stock.TryGetValue(need.TypeId, out var quantity) ? Math.Max(0, quantity) : 0;
            var runs = have / perRun;
            best = best is null ? runs : Math.Min(best.Value, runs);
            if (best == 0)
            {
                return 0;
            }
        }

        return best ?? 0;
    }

    /// <summary>竞争度 = 卖单挂单量 ÷ 日成交量。</summary>
    /// <param name="orderVolume">卖侧挂单量；null 表示缺数据。</param>
    /// <param name="dayVolume">日成交量；null 表示缺数据。</param>
    /// <returns>竞争度；任一侧为 null 或日成交量 ≤ 0 时返回 null（**不用 0 或 ∞ 顶替**）。</returns>
    /// <remarks>副作用：无。</remarks>
    public static double? Competitiveness(double? orderVolume, double? dayVolume)
    {
        if (orderVolume is null || dayVolume is null)
        {
            return null;
        }

        if (dayVolume.Value <= 0.0)
        {
            return null;
        }

        return orderVolume.Value / dayVolume.Value;
    }

    /// <summary>给出建仓 / 持有 / 清仓判定与依据。</summary>
    /// <param name="marginPct">利润率，0.15 = 15%；null 表示没有利润率数据。</param>
    /// <param name="dayVolume">日成交量；null 表示缺数据。</param>
    /// <param name="orderVolume">卖侧挂单量；null 表示缺数据。</param>
    /// <param name="notCaughtUp">成本未跟涨的残差，0.05 = 5%；null 或缺省表示不加这一条依据。</param>
    /// <returns>
    /// 判定 + 依据文案。判定顺序：流动性不足或过度拥挤 → 清仓；利润率、成交与竞争度均达标 → 建仓；
    /// 其余 → 持有。
    /// </returns>
    /// <remarks>
    /// 缺数据一律不当利好：日成交量与挂单量缺失时**不据此否决**（视作「不知道」），
    /// 但利润率缺失时**永远不会**给建仓 —— 那是拿 null 当利好。
    /// 依据文案里的数字按 v1 的 <c>:.0f</c> / <c>:.1f</c> 取整（半偶舍入），与 v1 逐字一致。
    /// 副作用：无。
    /// </remarks>
    public static InvestmentScore ScoreInvestment(
        double? marginPct,
        double? dayVolume,
        double? orderVolume,
        double? notCaughtUp = null)
    {
        var reasons = new List<string>();
        var ratio = Competitiveness(orderVolume, dayVolume);

        if (dayVolume is not null && dayVolume.Value < IlliquidDayVolume)
        {
            reasons.Add($"日成交量仅 {Fixed(dayVolume.Value, 0)}，卖不掉");
        }

        if (ratio is not null && ratio.Value >= CrowdedOrderRatio)
        {
            reasons.Add($"挂单量是日成交的 {Fixed(ratio.Value, 1)} 倍，排队远多于买盘");
        }

        if (reasons.Count != 0)
        {
            return new InvestmentScore(VerdictDump, reasons);
        }

        if (marginPct is not null
            && marginPct.Value >= BuildMinMargin
            && (dayVolume is null || dayVolume.Value >= BuildMinDayVolume)
            && (ratio is null || ratio.Value < BuildMaxOrderRatio))
        {
            reasons.Add($"利润率 {Fixed(marginPct.Value * 100.0, 1)}%，成交稳定");
            if (notCaughtUp is not null && notCaughtUp.Value > 0.0)
            {
                reasons.Add($"成本未跟涨（残差 +{Fixed(notCaughtUp.Value * 100.0, 1)}%），利润窗口还在");
            }

            return new InvestmentScore(VerdictBuild, reasons);
        }

        reasons.Add(marginPct is not null
            ? $"利润率 {Fixed(marginPct.Value * 100.0, 1)}%，未达建仓门槛"
            : "缺少利润率数据");

        return new InvestmentScore(VerdictHold, reasons);
    }

    /// <summary>按市场分类汇总卖价总额与占比（v1 <c>_shares</c>）。</summary>
    /// <param name="rows">盘点行，顺序即累加顺序。</param>
    /// <param name="total">进 <see cref="AppraisalResult.MarketTotal"/> 的合计，用作占比分母。</param>
    /// <returns>金额降序、同额按分类码位升序的分类行；无卖价的行不参与。</returns>
    /// <remarks>
    /// 分母是**可信合计**而不是各分类之和：全是不可信行时 total 为 0，此时每一行的 share 都是 0（不除零）。
    /// 分类为空串时归入「其他」。排序用稳定排序（LINQ <c>OrderBy</c>），与 v1 <c>sorted()</c> 一致。
    /// 副作用：无。
    /// </remarks>
    private static List<CategoryShare> Shares(IReadOnlyList<AppraisalRow> rows, double total)
    {
        var index = new Dictionary<string, int>(StringComparer.Ordinal);
        var buckets = new List<(string Category, int Count, double Total)>();

        foreach (var row in rows)
        {
            var amount = row.MarketTotal;
            if (amount is null)
            {
                continue;
            }

            var category = string.IsNullOrEmpty(row.Category) ? OtherCategory : row.Category;
            if (index.TryGetValue(category, out var position))
            {
                var bucket = buckets[position];
                buckets[position] = (category, bucket.Count + 1, bucket.Total + amount.Value);
            }
            else
            {
                index[category] = buckets.Count;
                buckets.Add((category, 1, amount.Value));
            }
        }

        var shares = new List<CategoryShare>(buckets.Count);
        foreach (var (category, count, amount) in buckets)
        {
            shares.Add(new CategoryShare(
                Category: category,
                Count: count,
                Total: amount,
                Share: total != 0.0 ? amount / total : 0.0));
        }

        // v1: sort(key=lambda s: (-s.total, s.category)) —— 金额降序，同额按分类升序。
        return shares
            .OrderByDescending(static share => share.Total)
            .ThenBy(static share => share.Category, StringComparer.Ordinal)
            .ToList();
    }

    /// <summary>ISK 金额可读化，null 返回长破折号（v1 <c>_isk</c>）。</summary>
    /// <param name="value">金额；null 表示没有数据。</param>
    /// <returns>带 T/B/M/K 单位的两位小数串，或千分位整数串。</returns>
    /// <remarks>
    /// 取第一个满足 |金额| ≥ 量级的单位（T → B → M → K），所以 0.5 亿会显示成 <c>50.00M</c>。
    /// 取整口径是 Python 的 <c>f"{x:,.2f}"</c>：固定两位小数、半偶舍入、千分位。
    /// 副作用：无。
    /// </remarks>
    internal static string Isk(double? value)
    {
        if (value is null)
        {
            return "—";
        }

        var amount = value.Value;
        if (Math.Abs(amount) >= Tera)
        {
            return Grouped(amount / Tera, 2) + "T";
        }

        if (Math.Abs(amount) >= Giga)
        {
            return Grouped(amount / Giga, 2) + "B";
        }

        if (Math.Abs(amount) >= Mega)
        {
            return Grouped(amount / Mega, 2) + "M";
        }

        if (Math.Abs(amount) >= Kilo)
        {
            return Grouped(amount / Kilo, 2) + "K";
        }

        return Grouped(amount, 0);
    }

    /// <summary>按 Python <c>f"{x:.Nf}"</c> 的口径格式化：固定小数位、半偶舍入、不变文化。</summary>
    /// <param name="value">数值。</param>
    /// <param name="digits">小数位数。</param>
    /// <returns>不含千分位的定点串。</returns>
    /// <remarks>副作用：无。</remarks>
    internal static string Fixed(double value, int digits) =>
        value.ToString("F" + digits.ToString(CultureInfo.InvariantCulture), CultureInfo.InvariantCulture);

    /// <summary>按 Python <c>f"{x:,.Nf}"</c> 的口径格式化：固定小数位、半偶舍入、千分位、不变文化。</summary>
    /// <param name="value">数值。</param>
    /// <param name="digits">小数位数。</param>
    /// <returns>带千分位的定点串。</returns>
    /// <remarks>副作用：无。</remarks>
    private static string Grouped(double value, int digits) =>
        value.ToString("N" + digits.ToString(CultureInfo.InvariantCulture), CultureInfo.InvariantCulture);
}

/// <summary>
/// 库存中的一行，已按 type_id 合并（v1 <c>AppraisalRow</c>）。
/// 金额类字段为 null 表示该维度**没有数据**，调用方不得当作 0。
/// </summary>
/// <param name="TypeId">物品 type_id。</param>
/// <param name="Name">物品名（仅供展示，不参与计算）。</param>
/// <param name="Quantity">数量。</param>
/// <param name="UnitPrice">卖单价（估值单价）；null 表示没市价。</param>
/// <param name="Reliable">
/// 卖价可信度**三态**：true 可信 / false 立不住 / null 未判定。
/// 取值来自 <c>Eve.Domain.Market.MarketDepth.SellPriceReliable</c>，本层只消费不判定。
/// </param>
/// <param name="Category">市场分类；空串按「其他」归类。</param>
/// <param name="CostPrice">成本价；null 表示没有成本数据（不参与成本倒挂判定）。</param>
/// <param name="DayVolume">日成交量；null 表示缺数据。</param>
/// <param name="SellVolume">卖侧挂单量；null 表示缺数据。</param>
public sealed record AppraisalRow(
    int TypeId,
    string Name,
    int Quantity,
    double? UnitPrice = null,
    bool? Reliable = null,
    string Category = "其他",
    double? CostPrice = null,
    double? DayVolume = null,
    double? SellVolume = null)
{
    /// <summary>按卖单价的总额；无卖价时为 null（v1 <c>market_total</c>）。</summary>
    /// <remarks>副作用：无。数量为负时结果同样为负，不夹取。</remarks>
    public double? MarketTotal => UnitPrice is null ? null : UnitPrice.Value * Quantity;
}

/// <summary>按市场分类汇总的一行（v1 <c>CategoryShare</c>）。</summary>
/// <param name="Category">分类名。</param>
/// <param name="Count">该分类里有卖价的物品种类数。</param>
/// <param name="Total">该分类的卖价总额。</param>
/// <param name="Share">占可信合计的比例（0–1）；合计为 0 时为 0。</param>
public readonly record struct CategoryShare(string Category, int Count, double Total, double Share);

/// <summary>摘要条的一个格子（v1 <c>summary_pairs()</c> 返回的 dict）。</summary>
/// <param name="Label">格子标题。</param>
/// <param name="Value">已格式化的显示值。</param>
/// <param name="Tone">配色语义：<see cref="AiMetrics.ToneNeutral"/> 或 <see cref="AiMetrics.ToneWarn"/>。</param>
public readonly record struct SummaryPair(string Label, string Value, string Tone);

/// <summary>
/// 盘点结果（v1 <c>AppraisalResult</c>）。
/// </summary>
/// <param name="MarketTotal">可信行的卖价合计（<see cref="AppraisalRow.Reliable"/> 为 null 的行也算可信）。</param>
/// <param name="UnreliableTotal">明确不可信行的卖价合计，**不计入** <paramref name="MarketTotal"/>。</param>
/// <param name="UnreliableCount">明确不可信的物品条数。</param>
/// <param name="ByCategory">按分类汇总，金额降序。</param>
/// <param name="DeadMoneyTotal">死钱金额（只统计可信且两侧成交都低于阈值的行）。</param>
/// <param name="DeadMoneyShare">死钱占可信合计的比例（0–1）；合计为 0 时为 0。</param>
/// <param name="CostInversionCount">成本价高于卖价的条数。</param>
/// <param name="ItemCount">参与盘点的行数（含没价与不可信行）。</param>
/// <param name="NoPriceCount">没有卖价的条数（两头都不计入，只在这里计数）。</param>
public sealed record AppraisalResult(
    double MarketTotal,
    double UnreliableTotal,
    int UnreliableCount,
    IReadOnlyList<CategoryShare> ByCategory,
    double DeadMoneyTotal,
    double DeadMoneyShare,
    int CostInversionCount,
    int ItemCount,
    int NoPriceCount = 0)
{
    /// <summary>摘要条的五个格子，供视图层渲染（v1 <c>summary_pairs()</c>，v1 里是 QML Repeater）。</summary>
    /// <returns>固定五格：总资产 / 卖价不可信 / 死钱 / 成本倒挂 / 物品种类。</returns>
    /// <remarks>
    /// 金额与百分比都在这里格式化好（<c>_isk</c> 口径与 <c>:.0f</c> 取整），调用方不要再转一遍。
    /// 有问题的格子给 <see cref="AiMetrics.ToneWarn"/>，其余给 <see cref="AiMetrics.ToneNeutral"/>。
    /// 副作用：无。
    /// </remarks>
    public IReadOnlyList<SummaryPair> SummaryPairs() =>
    [
        new SummaryPair("总资产", AiMetrics.Isk(MarketTotal), AiMetrics.ToneNeutral),
        new SummaryPair(
            $"卖价不可信（{UnreliableCount} 项）",
            AiMetrics.Isk(UnreliableTotal),
            UnreliableCount != 0 ? AiMetrics.ToneWarn : AiMetrics.ToneNeutral),
        new SummaryPair(
            "死钱",
            $"{AiMetrics.Fixed(DeadMoneyShare * 100.0, 0)}%",
            DeadMoneyShare >= 0.3 ? AiMetrics.ToneWarn : AiMetrics.ToneNeutral),
        new SummaryPair(
            "成本倒挂",
            $"{CostInversionCount} 项",
            CostInversionCount != 0 ? AiMetrics.ToneWarn : AiMetrics.ToneNeutral),
        new SummaryPair("物品种类", ItemCount.ToString(CultureInfo.InvariantCulture), AiMetrics.ToneNeutral),
    ];
}

/// <summary>单次运行的材料需求（v1 <c>MaterialNeed</c>）。</summary>
/// <param name="TypeId">材料 type_id。</param>
/// <param name="PerRun">ME 折算前的单次原始用量。</param>
public readonly record struct MaterialNeed(int TypeId, int PerRun);

/// <summary>可开工榜单里的一条缺料（v1 <c>StartableRow.missing</c> 的 <c>(type_id, short)</c> 元组）。</summary>
/// <param name="TypeId">缺的材料的 type_id。</param>
/// <param name="Shortfall">还差多少个（负数表示多出来的，v1 不做夹取）。</param>
/// <remarks>属性名用 <c>Shortfall</c> 而不是 v1 的 <c>short</c>：<c>Short</c> 是 C# 的整数类型关键字（CA1720 会告警），对外 JSON 键仍是 <c>short</c>。</remarks>
/// <summary>缺料的一项。</summary>
/// <param name="TypeId">材料 type_id。</param>
/// <param name="Shortfall">还差多少（已应用 ME）。</param>
/// <param name="Name">材料名；取不到时为 null。</param>
/// <remarks>
/// <c>Name</c> 放在末尾并给默认值，是为了不破坏已有的位置参数构造。
/// **没有名字时界面只能显示 <c>#11399 缺 5</c>**，用户得自己去查这是什么材料 ——
/// v1 能直接显示材料名，这是 v2 的倒退。
/// </remarks>
public readonly record struct MissingMaterial(int TypeId, int Shortfall, string? Name = null);

/// <summary>
/// 可开工榜单的一行（v1 <c>StartableRow</c>）。
/// 金额类字段为 null 表示**算不出来**，派生属性随之返回 null。
/// </summary>
public sealed record StartableRow
{
    /// <summary>构造一行可开工记录。</summary>
    /// <param name="productTypeId">产物 type_id。</param>
    /// <param name="productName">产物名。</param>
    /// <param name="blueprintTypeId">蓝图 type_id。</param>
    /// <param name="runs">可开工次数。</param>
    /// <param name="missing">缺料清单；null 等同 v1 的默认空元组。</param>
    /// <param name="materialCost">材料成本；null 表示算不出来。</param>
    /// <param name="outputValue">产物估值；null 表示算不出来。</param>
    /// <param name="hoursPerRun">单次运行耗时（小时）；null 表示未知。</param>
    public StartableRow(
        int productTypeId,
        string productName,
        int blueprintTypeId,
        int runs,
        IReadOnlyList<MissingMaterial>? missing = null,
        double? materialCost = null,
        double? outputValue = null,
        double? hoursPerRun = null)
    {
        ProductTypeId = productTypeId;
        ProductName = productName;
        BlueprintTypeId = blueprintTypeId;
        Runs = runs;
        Missing = missing ?? [];
        MaterialCost = materialCost;
        OutputValue = outputValue;
        HoursPerRun = hoursPerRun;
    }

    /// <summary>产物 type_id。</summary>
    public int ProductTypeId { get; init; }

    /// <summary>产物名。</summary>
    public string ProductName { get; init; }

    /// <summary>蓝图 type_id。</summary>
    public int BlueprintTypeId { get; init; }

    /// <summary>可开工次数。</summary>
    public int Runs { get; init; }

    /// <summary>缺料清单；构造时为 null 的已归一为空清单，不会返回 null。</summary>
    public IReadOnlyList<MissingMaterial> Missing { get; init; }

    /// <summary>材料成本；null 表示算不出来。</summary>
    public double? MaterialCost { get; init; }

    /// <summary>产物估值；null 表示算不出来。</summary>
    public double? OutputValue { get; init; }

    /// <summary>单次运行耗时（小时）；null 表示未知。</summary>
    public double? HoursPerRun { get; init; }

    /// <summary>单件毛利 = 产物估值 − 材料成本；任一金额缺失时为 null（v1 <c>profit</c>）。</summary>
    /// <remarks>副作用：无。可以为负。</remarks>
    public double? Profit => OutputValue is null || MaterialCost is null
        ? null
        : OutputValue.Value - MaterialCost.Value;

    /// <summary>每小时毛利 = 单件毛利 ÷ 单次耗时；毛利缺失或耗时 ≤ 0 时为 null（v1 <c>isk_per_hour</c>）。</summary>
    /// <remarks>
    /// 副作用：无。耗时为 NaN 时不拦（NaN 既不满足 ≤ 0 也不是「假值」），结果同样是 NaN —— 与 v1 一致；
    /// 真实数据里耗时来自蓝图表，不会出现 NaN。
    /// </remarks>
    public double? IskPerHour
    {
        get
        {
            var profit = Profit;
            var hours = HoursPerRun;
            if (profit is null || hours is null || hours.Value <= 0.0)
            {
                return null;
            }

            return profit.Value / hours.Value;
        }
    }

    /// <summary>缺口材料的条目数（v1 <c>shortfall_count</c>）。</summary>
    /// <remarks>副作用：无。</remarks>
    public int ShortfallCount => Missing.Count;

    /// <summary>工具层信封里的一项：字段名与 v1 <c>as_dict()</c> / 系统提示词一致。</summary>
    /// <returns>可直接 JSON 化的字典；金额缺数据时为 null（不是 0）。</returns>
    /// <remarks>副作用：无。每次调用返回新字典，调用方可以随意改。</remarks>
    public IReadOnlyDictionary<string, object?> AsDictionary()
    {
        var missing = new List<IReadOnlyDictionary<string, object?>>(Missing.Count);
        foreach (var item in Missing)
        {
            missing.Add(new Dictionary<string, object?>
            {
                ["type_id"] = item.TypeId,
                ["short"] = item.Shortfall,
            });
        }

        return new Dictionary<string, object?>
        {
            ["product_type_id"] = ProductTypeId,
            ["name"] = ProductName,
            ["blueprint_type_id"] = BlueprintTypeId,
            ["runs"] = Runs,
            ["missing"] = missing,
            ["material_cost"] = MaterialCost,
            ["output_value"] = OutputValue,
            ["profit"] = Profit,
            ["isk_per_hour"] = IskPerHour,
        };
    }
}

/// <summary>投资建议与触发依据（v1 <c>InvestmentScore</c>）。</summary>
public sealed record InvestmentScore
{
    /// <summary>构造投资建议。</summary>
    /// <param name="verdict">判定，取 <see cref="AiMetrics.VerdictBuild"/> / <see cref="AiMetrics.VerdictHold"/> / <see cref="AiMetrics.VerdictDump"/>。</param>
    /// <param name="reasons">依据文案，按判定顺序排列；null 等同 v1 的默认空列表。</param>
    public InvestmentScore(string verdict, IReadOnlyList<string>? reasons = null)
    {
        Verdict = verdict;
        Reasons = reasons ?? [];
    }

    /// <summary>判定，取值见 <see cref="AiMetrics.VerdictBuild"/> 等常量（保持字符串，与 JSON 契约一致）。</summary>
    public string Verdict { get; init; }

    /// <summary>依据文案，顺序与 v1 的追加顺序一致。</summary>
    public IReadOnlyList<string> Reasons { get; init; }

    /// <summary>人读标签；认不出的判定按「持有」兜底（v1 <c>label</c> 的 <c>dict.get(..., "持有")</c>）。</summary>
    /// <remarks>副作用：无。</remarks>
    public string Label => Verdict switch
    {
        AiMetrics.VerdictBuild => "建仓",
        AiMetrics.VerdictHold => "持有",
        AiMetrics.VerdictDump => "清仓",
        _ => "持有",
    };
}
