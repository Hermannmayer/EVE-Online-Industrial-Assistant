// 订单簿深度取价与卖单价可信度判定：纯函数，不碰 IO、框架与数据库。

namespace Eve.Domain.Market;

/// <summary>
/// 订单簿的一侧（v1 `domain/market_depth.py` 的 <c>SELL</c> / <c>BUY</c>）：
/// <see cref="Sell"/> 从低价往上累计，<see cref="Buy"/> 从高价往下累计。
/// </summary>
public enum BookSide
{
    /// <summary>
    /// 卖侧：从最低卖价往上累计。取值为 0，因此 <c>default(BookSide)</c> 就是卖侧，
    /// 与 v1「非 `"buy"` 一律按卖侧方向排序」的口径一致。
    /// </summary>
    Sell = 0,

    /// <summary>买侧：从最高买价往下累计。</summary>
    Buy = 1,
}

/// <summary>
/// 估值要用到的 4 个行情字段，对应 v1 <c>market_prices</c> 的同名列
/// （v1 <c>sell_price_reliable(row)</c> 只读 <c>sell_price</c> / <c>buy_price</c> /
/// <c>sell_volume</c> / <c>buy_volume</c> 这 4 个键）。
/// </summary>
/// <param name="SellPrice">最低卖单价；null 表示库里没有值（v1 的「键缺失」或「值 None」）。</param>
/// <param name="BuyPrice">最高买单价；null 含义同上。</param>
/// <param name="SellVolume">卖侧总挂单量；null 含义同上。</param>
/// <param name="BuyVolume">买侧总挂单量；null 含义同上。</param>
public sealed record MarketSnapshot(
    double? SellPrice,
    double? BuyPrice,
    double? SellVolume,
    double? BuyVolume);

/// <summary>
/// 订单簿深度取价与卖价可信度。全部纯函数、无状态、无 IO；
/// 数值口径与 v1 <c>domain/market_depth.py</c> 逐条对齐
/// （完整理由见 <c>docs/dev/module-notes.md</c> 的同名一节）。
/// </summary>
/// <remarks>
/// 直接取 <c>min(卖价)</c> / <c>max(买价)</c> 会被「只有一两个单位」的凑数挂单带偏：
/// 大型 EMP 立体炸弹 I（Jita）的卖单里有一笔 2 个 @543,800，真实深度却是 1,640 个 @995,900，
/// 成本核算因此严重偏低。两个函数分工不重叠 —— <see cref="DepthPrice"/> 解决「同一侧内部挑哪一档」，
/// <see cref="SellPriceReliable"/> 解决「这一侧的价能不能拿去估值」，**不得各自另写一份**。
/// </remarks>
public static class MarketDepth
{
    // ── 深度取价的阈值（来源：v1 core/constants.py，注释与数值一并继承）──

    /// <summary>
    /// 累计阈值比例：取该侧**总挂单量**的 1%（v1 <c>PRICE_DEPTH_VOLUME_PCT = 0.01</c>）。
    /// </summary>
    public const double PriceDepthVolumePct = 0.01;

    /// <summary>
    /// 阈值下限 5 个单位（v1 <c>PRICE_DEPTH_MIN_UNITS = 5</c>）：
    /// 挂单量太小时不受比例约束（总量 100 的 1% 只有 1 个单位，剔除不动）。
    /// </summary>
    public const int PriceDepthMinUnits = 5;

    /// <summary>
    /// 盘口总量低于 50 时不剔除薄单（v1 <c>PRICE_DEPTH_MIN_BOOK = 50</c>）：
    /// 整个市场都很薄时，薄单就是真实价。
    /// </summary>
    public const int PriceDepthMinBook = 50;

    // ── 卖价可信度的阈值（来源：v1 core/constants.py 的 PRICE_CREDIBLE_*，实测证据见该文件注释）──

    /// <summary>
    /// 卖侧盘口量达到 100 即认为卖价立得住（v1 <c>PRICE_CREDIBLE_MIN_SELL_VOLUME = 100</c>）。
    /// </summary>
    public const int PriceCredibleMinSellVolume = 100;

    /// <summary>
    /// 卖侧量相对买侧量的最低比例 1%（v1 <c>PRICE_CREDIBLE_SELL_BUY_VOLUME_RATIO = 0.01</c>）。
    /// </summary>
    public const double PriceCredibleSellBuyVolumeRatio = 0.01;

    /// <summary>
    /// 按挂单量累计取价：跳过「只有一两个单位」的凑数挂单，取累计量首次达到阈值的那一档价格。
    /// </summary>
    /// <param name="levels">
    /// 该侧的挂单档位 <c>(价格, 剩余挂单量)</c>，**顺序无关**（内部按 <paramref name="side"/> 排序）。
    /// 不校验脏数据：负挂单量按 v1 原样参与累计，不做夹取。
    /// </param>
    /// <param name="side">
    /// <see cref="BookSide.Sell"/> = 从最低价往上累计；<see cref="BookSide.Buy"/> = 从最高价往下累计。
    /// </param>
    /// <returns>
    /// 取到的价格；<paramref name="levels"/> 为空时返回 <c>null</c>（v1 的 <c>None</c>）。
    /// </returns>
    /// <remarks>
    /// 阈值 = <c>max(PriceDepthMinUnits, min(该侧总量 × PriceDepthVolumePct, 该侧挂单量的中位数))</c>。
    /// 中位数是第二道上限，也是必须的一道：EVE 常见「1 ISK × 巨量」的钓鱼挂单，
    /// 若只按总量比例定阈值，一笔 1 ISK × 1,000,000 会把阈值抬到超过真实挂单量，买价直接跌到 1 ISK。
    /// 该侧总量低于 <see cref="PriceDepthMinBook"/> 时**不剔除薄单**，直接返回排序后的第一档价格。
    /// 中位数按 Python <c>statistics.median</c> 语义：偶数个取中间两个的平均（先按量排序再取中，不是价格序里的中间项）。
    /// 副作用：无。入参序列只枚举一次。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="levels"/> 为 null（v1 对 None 抛 TypeError，同样不返回默认值）。</exception>
    public static double? DepthPrice(IEnumerable<(double Price, long Volume)> levels, BookSide side)
    {
        ArgumentNullException.ThrowIfNull(levels);

        // 排序方向与 v1 的 reverse=side=="buy" 等价；OrderBy 是稳定排序，与 Python sorted 一致。
        var ordered = side == BookSide.Buy
            ? levels.OrderByDescending(level => level.Price).ToList()
            : levels.OrderBy(level => level.Price).ToList();

        if (ordered.Count == 0)
        {
            return null;
        }

        var total = 0L;
        foreach (var (_, volume) in ordered)
        {
            total += volume;
        }

        // 总量低于 PRICE_DEPTH_MIN_BOOK：整个市场都很薄，薄单就是真实价，取极值。
        if (total < PriceDepthMinBook)
        {
            return ordered[0].Price;
        }

        var volumes = new long[ordered.Count];
        for (var i = 0; i < ordered.Count; i++)
        {
            volumes[i] = ordered[i].Volume;
        }

        Array.Sort(volumes);
        var middle = volumes.Length / 2;
        var median = volumes.Length % 2 == 1
            ? (double)volumes[middle]
            : ((double)volumes[middle - 1] + volumes[middle]) / 2.0;

        var threshold = Math.Max(PriceDepthMinUnits, Math.Min(total * PriceDepthVolumePct, median));

        var cumulative = 0L;
        foreach (var (price, volume) in ordered)
        {
            cumulative += volume;
            if (cumulative >= threshold)
            {
                return price;
            }
        }

        // 兜底：threshold ≤ 总量，正常不会走到这里（v1 同样保留这一行）。
        return ordered[^1].Price;
    }

    /// <summary>
    /// 卖单价能不能拿去估值 —— **三态**判定，纯函数，只读 <see cref="MarketSnapshot"/> 的 4 个字段。
    /// </summary>
    /// <param name="row">行情快照；字段为 null 等同于 v1 的「键缺失 / 值为 None」。</param>
    /// <returns>
    /// 三态，调用方必须按三种语义分开处理：
    /// <list type="bullet">
    /// <item>
    /// <description>
    /// <c>null</c>：**没有卖单价**（缺失 / null / ≤ 0）—— 本来就没价可估，谈不上可不可信。
    /// 调用方据此把这类行**不计入**「不可信」统计，否则没市价的物品（基础矿物等）
    /// 会把「N 项未计入」刷成大数字，失去意义。
    /// </description>
    /// </item>
    /// <item>
    /// <description>
    /// <c>false</c>：有卖单价但**立不住**，其中两种情形：
    /// ① 卖侧盘口量低于 <see cref="PriceCredibleMinSellVolume"/>，且相对买侧不足
    /// <see cref="PriceCredibleSellBuyVolumeRatio"/> —— 极薄的单边，一笔离谱卖单就是「最低卖价」；
    /// ② 没有买单价（缺失 / null / ≤ 0）——「卖得掉」这件事根本没有对手盘作证。
    /// </description>
    /// </item>
    /// <item>
    /// <description>
    /// <c>true</c>：可信，可以拿去估值。两侧都很薄的品种只要卖侧 ≥
    /// <see cref="PriceCredibleMinSellVolume"/> 就放行 —— 薄但真实的市场不该被误杀
    /// （实例：内部隔层卖侧 486 件 / 买侧 85.9 万件）。
    /// </description>
    /// </item>
    /// </list>
    /// </returns>
    /// <remarks>
    /// 副作用：无。判据只认「卖侧盘口在绝对量级上立不立得住」，**不看价格倍数** ——
    /// 价格倍数会把薄单当真实价。实测病灶：type 23165 隔热剂（Jita）卖侧只有 1 笔 4 件 @68,000,000，
    /// 买侧 7 笔共 2,034,545 件 @1~12 ISK，库里 3 件库存按卖价估成 135.42 亿 ISK，
    /// 按买盘实际只值 8,504 ISK（价差 5,700~7,500 倍）。
    /// 容错语义见 <see cref="BookVolume"/>：缺失 / null / NaN / 负数一律按 0，绝不因为脏数据抛异常。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="row"/> 为 null（v1 对 None 抛 AttributeError）。</exception>
    public static bool? SellPriceReliable(MarketSnapshot row)
    {
        ArgumentNullException.ThrowIfNull(row);

        if (BookVolume(row.SellPrice) <= 0)
        {
            return null;
        }

        if (BookVolume(row.BuyPrice) <= 0)
        {
            return false;
        }

        var sellVolume = BookVolume(row.SellVolume);
        if (sellVolume >= PriceCredibleMinSellVolume)
        {
            return true;
        }

        return sellVolume >= BookVolume(row.BuyVolume) * PriceCredibleSellBuyVolumeRatio;
    }

    /// <summary>
    /// 盘口量/价的容错取值（v1 <c>_book_volume</c> 的强类型版本）：**缺失、null、NaN、负数一律按 0**。
    /// </summary>
    /// <param name="raw">原始值；null 表示该列缺失或值为 None。</param>
    /// <returns>非负数值；认不出时为 0。</returns>
    /// <remarks>
    /// 副作用：无。v1 先 <c>row.get(key) or 0</c> 再 <c>max(0.0, float(raw))</c>：
    /// 字符串、dict、list 这类「非数值」在强类型入参下不可达，剩下的等价情形只有两种 ——
    /// null（缺失 / None）与 NaN（v1 的 <c>float("nan")</c>）。NaN 必须显式拦掉：
    /// Python 的 <c>max(0.0, nan)</c> 返回 0.0，而 C# 的 <c>Math.Max</c> 会把 NaN 传染出去，
    /// 一旦泄漏到后续比较，`SellPriceReliable` 会在 NaN 上给出与 v1 相反的结果。
    /// 买卖两侧的**价格**也走这个取值：v1 就是拿同一个函数读 <c>sell_price</c> / <c>buy_price</c>，不做区分。
    /// </remarks>
    private static double BookVolume(double? raw)
    {
        if (raw is null)
        {
            return 0.0;
        }

        var value = raw.Value;
        if (double.IsNaN(value))
        {
            return 0.0;
        }

        return Math.Max(0.0, value);
    }
}
