// 合同「值不值得」判定：纯计算，无 DB / UI / 缓存 —— v1 `domain/contract_analysis.py` 的移植，数值与边界逐条对齐。

using System.Globalization;
using Eve.Domain.Formulas;

namespace Eve.Domain.Contracts;

/// <summary>
/// 合同判定层（v1 <c>domain/contract_analysis.py</c>）：三个子页共用的口径都收在这里。
/// 拍卖 / 物品交换 → 内容物市价 vs 合同价；含蓝图合同 → 蓝图市价 + 制造利润再与合同价比；
/// 运输合同 → 每跳 / 每方每跳 ISK（跳数由调用方算好传进来 —— 本地 BFS 要查星门图，不属于「纯计算」）。
/// </summary>
/// <remarks>
/// <para>
/// **价格缺失绝不静默当 0**（迁移计划 §2.2 的 P1/P2、§2.1 的 N7）：一件没价的物品按 0 计，会把
/// 「总市价」压低成假信号，让用户以为合同大幅折价。三条一起用，缺一不可：
/// </para>
/// <list type="number">
/// <item>
/// <description>缺价**单独计数**（<c>UnpricedItems</c>），**不进** <c>MarketValue</c> 合计；</description>
/// </item>
/// <item>
/// <description>
/// <c>Status</c> 用状态码区分「没物品 / 全缺价 / 部分缺价 / 全有价」，界面按码分支、不解析中文文案；
/// </description>
/// </item>
/// <item>
/// <description>
/// 能判定为「算不出来」的派生量一律给 <c>null</c>（剩余时间、价差、价差%、每跳 ISK、每方每跳、
/// 报酬抵押比），由界面显示「—」，**不拿 0 兜底**。
/// </description>
/// </item>
/// </list>
/// <para>
/// 时钟由调用方注入（架构文档 §4.1：Domain 不读系统时钟）：v1 的 <c>now=None</c> 默认取
/// <c>datetime.now(UTC)</c>，v2 改由 <c>Eve.Kernel.IClock.UtcNow</c> 在调用点提供，故本层所有
/// 涉时入口的 <c>now</c> 都是必填参数。除该参数的来源外，计算口径与 v1 完全一致。
/// </para>
/// </remarks>
public static class ContractAnalysis
{
    // ── 判定结果的状态码 —— 界面**按码分支**，不解析中文文案（v1 同名常量）──

    /// <summary>有物品且全部有价（v1 <c>STATUS_OK = "ok"</c>）。</summary>
    public const string StatusOk = "ok";

    /// <summary>合同里没有物品 —— 运输合同，或物品还没拉下来（v1 <c>STATUS_NO_ITEMS = "no_items"</c>）。</summary>
    public const string StatusNoItems = "no_items";

    /// <summary>有物品但一件都查不到价；此时市价是 0、价差等于「−合同价」，界面必须显示「—」（v1 <c>STATUS_NO_PRICE</c>）。</summary>
    public const string StatusNoPrice = "no_price";

    /// <summary>部分物品缺价 —— 市价偏低、价差仅供参考（v1 <c>STATUS_PARTIAL_PRICE</c>）。</summary>
    public const string StatusPartialPrice = "partial_price";

    // ── 拍卖的到手方式 —— 同样是界面比对的字符串（v1 里的字面量）──

    /// <summary>有一口价，按买断价算（v1 <c>entry_kind = "buyout"</c>）。</summary>
    public const string EntryKindBuyout = "buyout";

    /// <summary>没有一口价，按当前出价算 —— 它是**下限**，实际成交会更高（v1 <c>entry_kind = "bid"</c>）。</summary>
    public const string EntryKindBid = "bid";

    /// <summary>
    /// 合同行前面画几件物品的图标。3 件足以看出「里面是什么」，再多会挤掉标题（v1 <c>ICON_ITEM_LIMIT = 3</c>）。
    /// </summary>
    public const int IconItemLimit = 3;

    /// <summary>
    /// ESI 的 <c>date_expired</c> → 时刻；解析不出返回 <c>null</c>（v1 <c>parse_expiry</c> 的 <c>None</c>）。
    /// </summary>
    /// <param name="dateExpired">
    /// ISO 8601 字符串，典型值 <c>2026-09-21T12:00:00Z</c>；null、空串与任何认不出的文本都算解析失败。
    /// </param>
    /// <returns>带偏移量的时刻；解析失败返回 <c>null</c>。带 <c>Z</c> 或 <c>±hh:mm</c> 时偏移量原样保留。</returns>
    /// <remarks>
    /// 副作用：无。逐条对拍后只剩 3 处差异，全部落在 ESI 不会产出的输入上：
    /// ① 无时区的字符串（<c>2026-09-21T12:00:00</c>、<c>2026-09-21</c>）按 UTC 解释 —— v1 会返回一个
    /// naive datetime，随后在 <c>remaining_seconds</c> 里与带时区的 <c>now</c> 相减直接抛 TypeError，
    /// 这里不给 v2 留这种坑；
    /// ② ISO 基本格式（<c>20260921T120000Z</c>）v1 的 <c>fromisoformat</c> 能解析，这里返回 <c>null</c>；
    /// ③ 小写 <c>z</c> 结尾 v1 判为失败，这里按 ISO 8601 接受。
    /// 其余形态（<c>Z</c> / <c>±hh:mm</c> / <c>±hhmm</c> / <c>±hh</c> / 空格分隔 / 微秒 / 空串 / 非日期）
    /// 与 v1 逐条一致。认不出的输入一律返回 <c>null</c>，**不抛异常**。
    /// </remarks>
    public static DateTimeOffset? ParseExpiry(string? dateExpired)
    {
        if (string.IsNullOrEmpty(dateExpired))
        {
            return null;
        }

        return DateTimeOffset.TryParse(
            dateExpired,
            CultureInfo.InvariantCulture,
            DateTimeStyles.AssumeUniversal,
            out var parsed)
            ? parsed
            : null;
    }

    /// <summary>距离过期还有多少秒；已过期为负；解析不出返回 <c>null</c>（v1 <c>remaining_seconds</c>）。</summary>
    /// <param name="dateExpired">核算起点，口径同 <see cref="ParseExpiry"/>。</param>
    /// <param name="now">当前时刻，由调用方注入（v2 传 <c>IClock.UtcNow</c>）。</param>
    /// <returns>
    /// 整秒数，**向零截断**（v1 的 <c>int(total_seconds())</c>：早 0.9 秒到期的算 0 秒）；
    /// <paramref name="dateExpired"/> 解析不出时为 <c>null</c>。
    /// </returns>
    /// <remarks>
    /// 副作用：无。用 <see cref="long"/> 承载：v1 的 Python int 无上限，而 DateTimeOffset 的跨度
    /// （±9999 年）换算成秒已超出 int 范围。按 Ticks 整除而不是 <c>TotalSeconds</c> 再截断：
    /// 后者在整数边界上会被浮点误差带到相邻的秒。
    /// </remarks>
    public static long? RemainingSeconds(string? dateExpired, DateTimeOffset now)
    {
        var expiry = ParseExpiry(dateExpired);
        if (expiry is null)
        {
            return null;
        }

        return (expiry.Value - now).Ticks / TimeSpan.TicksPerSecond;
    }

    /// <summary>合同内容物的数量合计（v1 <c>total_quantity</c>）。</summary>
    /// <param name="items">合同里的物品；空序列得 0。</param>
    /// <returns>各件 <see cref="ContractItem.Quantity"/> 之和。**不加绝对值**，负数原样参与。</returns>
    /// <remarks>
    /// 副作用：无。v1 是任意精度 int，这里用 <see cref="long"/> 并按回绕处理（<c>unchecked</c>）——
    /// 真实合同的数量距 long 上限有十几个数量级，不会溢出；但不能用 LINQ 的 <c>Sum</c>，
    /// 它对 long 是 checked、溢出会抛异常。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="items"/> 为 null（v1 对 None 抛 TypeError）。</exception>
    public static long TotalQuantity(IEnumerable<ContractItem> items)
    {
        ArgumentNullException.ThrowIfNull(items);

        var total = 0L;
        foreach (var item in items)
        {
            unchecked
            {
                total += item.Quantity;
            }
        }

        return total;
    }

    /// <summary>
    /// 合同内容物的市场总价（v1 <c>market_value</c>）：
    /// <c>(总价, 有价的物品数, 缺价的物品数)</c>。
    /// </summary>
    /// <param name="items">合同里的物品；**一条都没有时三项都是 0**（此时看 <c>Status</c> 判「没物品」）。</param>
    /// <param name="priceMap">单价表；**查不到**、单价 ≤ 0 都算缺价。</param>
    /// <returns>三个数一一对应 v1 的返回值：缺价的物品只计数，**不按 0 计入总价**。</returns>
    /// <remarks>
    /// 副作用：无。蓝图复制品按它自己的市价算 —— 市价里已经含了可运行数，不再乘 <c>runs</c>。
    /// 单价 ≤ 0 与「查不到」同等对待（v1 的 <c>unit is None or unit &lt;= 0</c>）：0 不是「白送」，
    /// 是「没数据」。数量为 0 但单价有效的物品算**有价**（v1 同样的走向），只是贡献 0 ISK。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="items"/> 或 <paramref name="priceMap"/> 为 null。</exception>
    public static MarketValueResult MarketValue(IEnumerable<ContractItem> items, PriceMap priceMap)
    {
        ArgumentNullException.ThrowIfNull(items);
        ArgumentNullException.ThrowIfNull(priceMap);

        var total = 0.0;
        var priced = 0;
        var missing = 0;
        foreach (var item in items)
        {
            if (!priceMap.TryGetUnitPrice(item.TypeId, out var unitPrice) || unitPrice <= 0)
            {
                missing++;
                continue;
            }

            total += unitPrice * item.Quantity;
            priced++;
        }

        return new MarketValueResult(total, priced, missing);
    }

    /// <summary>
    /// 合同行前面该画哪几件物品的图标（v1 <c>icon_type_ids</c>）：按「单价 × 数量」降序取前
    /// <paramref name="limit"/> 件，同 type_id 只画一次。
    /// </summary>
    /// <param name="items">合同里的物品。</param>
    /// <param name="priceMap">单价表；查不到的按「没价」处理，不当 0 参与价值排序。</param>
    /// <param name="limit">最多返回几个 type_id，默认 <see cref="IconItemLimit"/>。</param>
    /// <returns>按重要程度排好的 type_id 列表；<paramref name="limit"/> &gt; 0 时最多 <paramref name="limit"/> 个。</returns>
    /// <remarks>
    /// 副作用：无。取「值钱的」而不是「列在前面的」：一份合同动辄几十件，排第一的往往是顺手塞的杂物，
    /// 看图标的人想知道的是这份合同的核心是什么。缺价的物品**排在有价的之后**（内部再按数量降序），
    /// 不拿 0 参与价值排序 —— 否则缺价时大家并列，排序退化成「数据库给什么序就什么序」，
    /// 同一份合同每次刷新图标都在变。排序键完全确定（单价分组 → 价值 → 数量 → type_id），
    /// 结果与输入顺序无关。type_id 为 0 的物品被跳过（v1 的 <c>if type_id</c>）。
    /// <paramref name="limit"/> ≤ 0 时仍会先收下第一件再停 —— 与 v1 的循环顺序（先收再判）一致。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="items"/> 或 <paramref name="priceMap"/> 为 null。</exception>
    public static IReadOnlyList<int> IconTypeIds(
        IEnumerable<ContractItem> items,
        PriceMap priceMap,
        int limit = IconItemLimit)
    {
        ArgumentNullException.ThrowIfNull(items);
        ArgumentNullException.ThrowIfNull(priceMap);

        var ranked = new List<(int TypeId, double UnitPrice, long Quantity)>();
        foreach (var item in items)
        {
            ranked.Add((
                item.TypeId,
                priceMap.TryGetUnitPrice(item.TypeId, out var unitPrice) ? unitPrice : 0.0,
                item.Quantity));
        }

        var ordered = ranked
            .OrderBy(entry => entry.UnitPrice > 0 ? 0 : 1)
            .ThenBy(entry => -(entry.UnitPrice * entry.Quantity))
            .ThenBy(entry => -entry.Quantity)
            .ThenBy(entry => entry.TypeId);

        var result = new List<int>();
        foreach (var (typeId, _, _) in ordered)
        {
            if (typeId != 0 && !result.Contains(typeId))
            {
                result.Add(typeId);
            }

            if (result.Count >= limit)
            {
                break;
            }
        }

        return result;
    }

    /// <summary>
    /// <c>(价差, 价差%)</c>（v1 <c>price_diff</c>）。任一入参为 <c>null</c> 或成本 ≤ 0 时百分比无法定义。
    /// </summary>
    /// <param name="value">内容物市价；null 表示没算出来。</param>
    /// <param name="cost">拿到手要花多少钱；null 表示不知道。</param>
    /// <returns>
    /// 价差 = <paramref name="value"/> − <paramref name="cost"/>（可为负：买贵了）；
    /// 价差% = 价差 ÷ 成本 × 100，**成本 ≤ 0 时是 <c>null</c>**（0 成本算不出百分比，也不能给 ∞）。
    /// 入参有 null 时两项都是 <c>null</c>。
    /// </returns>
    /// <remarks>
    /// 副作用：无。乘法与除法顺序为 <c>diff / cost * 100.0</c>，与 v1 逐位一致。
    /// 负成本（脏数据）与 0 成本一样不给百分比，但价差照常给 —— v1 的判据只有 <c>cost &gt; 0</c>。
    /// </remarks>
    public static PriceDiffResult PriceDiff(double? value, double? cost)
    {
        if (value is null || cost is null)
        {
            return new PriceDiffResult(null, null);
        }

        var diff = value.Value - cost.Value;
        return new PriceDiffResult(diff, cost.Value > 0 ? diff / cost.Value * 100.0 : null);
    }

    /// <summary>
    /// 拍卖合同（v1 <c>auction_metrics</c>）：把「内容物市价」与「要花多少钱拿到手」比。
    /// </summary>
    /// <param name="contract">合同的价格与时间字段。</param>
    /// <param name="items">合同里的物品。</param>
    /// <param name="priceMap">单价表。</param>
    /// <param name="now">当前时刻，由调用方注入。</param>
    /// <returns>13 个字段，语义与 v1 返回的 dict 一一对应。</returns>
    /// <remarks>
    /// 副作用：无。一口价（<see cref="Contract.Buyout"/> &gt; 0）能直接买断，按它算
    /// （<see cref="EntryKindBuyout"/>）；没有一口价就要继续叫价，按当前出价
    /// （<see cref="Contract.Price"/>，<see cref="EntryKindBid"/>）算 —— **后者是下限**，实际会更高。
    /// 一口价为负同样走「没有一口价」分支（v1 的判据就是 <c>buyout &gt; 0</c>）。
    /// 全部缺价时市价是 0，价差因此等于「−合同价」；这种行**不可作结论**，界面按
    /// <see cref="StatusNoPrice"/> 显示「—」。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="contract"/>、<paramref name="items"/> 或 <paramref name="priceMap"/> 为 null。</exception>
    public static AuctionMetricsResult AuctionMetrics(
        Contract contract,
        IEnumerable<ContractItem> items,
        PriceMap priceMap,
        DateTimeOffset now)
    {
        ArgumentNullException.ThrowIfNull(contract);
        ArgumentNullException.ThrowIfNull(items);
        ArgumentNullException.ThrowIfNull(priceMap);

        var itemList = Materialize(items);
        var buyout = contract.Buyout;
        var currentBid = contract.Price;
        var hasBuyout = buyout > 0;
        var entryCost = hasBuyout ? buyout : currentBid;

        var market = MarketValue(itemList, priceMap);
        var diff = PriceDiff(market.Total, entryCost);

        return new AuctionMetricsResult(
            MarketValue: market.Total,
            PricedItems: market.Priced,
            UnpricedItems: market.Missing,
            TotalQuantity: TotalQuantity(itemList),
            VolumeM3: contract.Volume,
            RemainingSeconds: RemainingSeconds(contract.DateExpired, now),
            Status: ValueStatus(itemList.Count > 0, market.Priced, market.Missing),
            Buyout: buyout,
            CurrentBid: currentBid,
            EntryCost: entryCost,
            EntryKind: hasBuyout ? EntryKindBuyout : EntryKindBid,
            PriceDiff: diff.Diff,
            DiffPercent: diff.Percent);
    }

    /// <summary>
    /// 物品交换合同（v1 <c>exchange_metrics</c>）：内容物市价 vs 合同标价
    /// <see cref="Contract.Price"/>。
    /// </summary>
    /// <param name="contract">合同的价格与时间字段。</param>
    /// <param name="items">合同里的物品。</param>
    /// <param name="priceMap">单价表。</param>
    /// <param name="now">当前时刻，由调用方注入。</param>
    /// <returns>10 个字段，语义与 v1 返回的 dict 一一对应。</returns>
    /// <remarks>
    /// 副作用：无。含蓝图的合同**不走这里**（制造利润算不进来），由
    /// <see cref="BlueprintExchangeMetrics"/> 负责；两者只在是否含蓝图这一点上不同。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="contract"/>、<paramref name="items"/> 或 <paramref name="priceMap"/> 为 null。</exception>
    public static ExchangeMetricsResult ExchangeMetrics(
        Contract contract,
        IEnumerable<ContractItem> items,
        PriceMap priceMap,
        DateTimeOffset now)
    {
        ArgumentNullException.ThrowIfNull(contract);
        ArgumentNullException.ThrowIfNull(items);
        ArgumentNullException.ThrowIfNull(priceMap);

        var itemList = Materialize(items);
        var cost = contract.Price;

        var market = MarketValue(itemList, priceMap);
        var diff = PriceDiff(market.Total, cost);

        return new ExchangeMetricsResult(
            MarketValue: market.Total,
            PricedItems: market.Priced,
            UnpricedItems: market.Missing,
            TotalQuantity: TotalQuantity(itemList),
            VolumeM3: contract.Volume,
            RemainingSeconds: RemainingSeconds(contract.DateExpired, now),
            Status: ValueStatus(itemList.Count > 0, market.Priced, market.Missing),
            EntryCost: cost,
            PriceDiff: diff.Diff,
            DiffPercent: diff.Percent);
    }

    /// <summary>
    /// 一份蓝图按 <c>runs</c> 次作业制造出来能赚多少（产物市价 − 材料成本），
    /// v1 <c>manufacturing_profit</c>。
    /// </summary>
    /// <param name="blueprintItem">合同里的那张蓝图（BPC 用它的 <see cref="ContractItem.Runs"/> 与 ME）。</param>
    /// <param name="recipe">配方；<see cref="BlueprintRecipe.Materials"/> 为 null 按空序列处理。</param>
    /// <param name="priceMap">单价表，需覆盖产物与全部材料。</param>
    /// <returns>一份蓝图的利润，单位 ISK；任一**材料**或**产物**缺价时返回 0。</returns>
    /// <remarks>
    /// 副作用：无。四条口径：
    /// ① 材料量走 <see cref="ManufacturingFormulas.CalcMaterialForRuns"/>（ME 的单一定义处，含「单件材料豁免 ME」）；
    /// ② 任一材料缺价返回 0 —— 这样的成本是低估的，算出来的「利润」是假的；
    /// ③ 产物缺价返回 0；
    /// ④ BPO（<see cref="ContractItem.IsBlueprintCopy"/> 为假）没有作业数上限，按 1 次作业估。
    /// <see cref="ContractItem.Runs"/> 为 null、0 或负数都按 1 次（v1 <c>max(1, int(runs or 1))</c>）；
    /// 产物数量 0 兜底成 1（v1 的 <c>or 1</c>），负数原样参与。
    /// 返回 0 与「利润正好是 0」不可区分 —— v1 就是这么定的，调用方据 <c>UnpricedItems</c> 自行判断。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="recipe"/> 或 <paramref name="priceMap"/> 为 null。</exception>
    public static double ManufacturingProfit(
        ContractItem blueprintItem,
        BlueprintRecipe recipe,
        PriceMap priceMap)
    {
        ArgumentNullException.ThrowIfNull(recipe);
        ArgumentNullException.ThrowIfNull(priceMap);

        var runs = blueprintItem.IsBlueprintCopy ? Math.Max(1, blueprintItem.Runs ?? 1) : 1;
        var meLevel = blueprintItem.MaterialEfficiency ?? 0;

        if (!priceMap.TryGetUnitPrice(recipe.ProductTypeId, out var productUnitPrice) || productUnitPrice <= 0)
        {
            return 0.0;
        }

        // v1 写的是 int(recipe.get("output_qty") or 1)：缺键与 0 都兜底成 1，负数原样参与。
        var outputQty = recipe.OutputQty == 0 ? 1 : recipe.OutputQty;
        var revenue = productUnitPrice * outputQty * runs;

        var cost = 0.0;
        if (recipe.Materials is not null)
        {
            foreach (var (materialTypeId, baseQuantity) in recipe.Materials)
            {
                if (!priceMap.TryGetUnitPrice(materialTypeId, out var materialUnitPrice) || materialUnitPrice <= 0)
                {
                    return 0.0;
                }

                cost += materialUnitPrice
                    * ManufacturingFormulas.CalcMaterialForRuns(baseQuantity, meLevel: meLevel, runs: runs);
            }
        }

        return revenue - cost;
    }

    /// <summary>
    /// 含蓝图的物品交换合同（v1 <c>blueprint_exchange_metrics</c>）：
    /// 合同价值 = **蓝图本身市价 + 制造利润**（其余非蓝图物品按普通市价计），再与合同标价比。
    /// </summary>
    /// <param name="contract">合同的价格与时间字段。</param>
    /// <param name="items">合同里的物品。</param>
    /// <param name="priceMap">单价表，需覆盖合同物品、产物与全部材料（只查合同物品算不出制造利润）。</param>
    /// <param name="recipes"><c>{蓝图 type_id: 配方}</c>；查不到的蓝图只算它自己的市价、不贡献制造利润。</param>
    /// <param name="blueprintTypeIds">
    /// **蓝图身份**的判据（由 <c>services/item_kind</c> 给出），null 等同 v1 的默认空集合。
    /// 不能只看「有没有配方」—— 库里查不到配方时，那份合同会在界面上显示成「不含蓝图」，
    /// 而它明明是蓝图合同。
    /// </param>
    /// <param name="now">当前时刻，由调用方注入。</param>
    /// <returns>14 个字段，语义与 v1 返回的 dict 一一对应。</returns>
    /// <remarks>
    /// 副作用：无。<c>BlueprintValue</c> 与 <c>ManufacturingProfit</c> **分开给**，界面要能拆开看 ——
    /// 「蓝图贵」和「造出来赚钱」是两回事，合并成一个数字没法判断贵在哪。
    /// 缺价的物品只计入 <c>UnpricedItems</c>，既不进 <c>BlueprintValue</c> 也不进 <c>OtherValue</c>，
    /// 因此 <c>BlueprintCount</c> 只数**有价**的蓝图。
    /// 不在 <paramref name="blueprintTypeIds"/> 里、且没有配方的物品进 <c>OtherValue</c>；
    /// 配方存在（即使不在身份集合里）同样按蓝图处理 —— 与 v1 的判据一致。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="contract"/>、<paramref name="items"/>、<paramref name="priceMap"/> 或 <paramref name="recipes"/> 为 null。</exception>
    public static BlueprintExchangeMetricsResult BlueprintExchangeMetrics(
        Contract contract,
        IEnumerable<ContractItem> items,
        PriceMap priceMap,
        IReadOnlyDictionary<int, BlueprintRecipe> recipes,
        IReadOnlyCollection<int>? blueprintTypeIds,
        DateTimeOffset now)
    {
        ArgumentNullException.ThrowIfNull(contract);
        ArgumentNullException.ThrowIfNull(items);
        ArgumentNullException.ThrowIfNull(priceMap);
        ArgumentNullException.ThrowIfNull(recipes);

        var itemList = Materialize(items);
        var blueprintIds = blueprintTypeIds is null ? [] : new HashSet<int>(blueprintTypeIds);
        var blueprintValue = 0.0;
        var blueprintProfit = 0.0;
        var otherValue = 0.0;
        var blueprintCount = 0;
        var priced = 0;
        var missing = 0;

        foreach (var item in itemList)
        {
            if (!priceMap.TryGetUnitPrice(item.TypeId, out var unitPrice) || unitPrice <= 0)
            {
                missing++;
                continue;
            }

            priced++;

            BlueprintRecipe? recipe = null;
            var hasRecipe = recipes.TryGetValue(item.TypeId, out recipe);
            if (!hasRecipe && !blueprintIds.Contains(item.TypeId))
            {
                otherValue += unitPrice * item.Quantity;
                continue;
            }

            blueprintCount++;
            blueprintValue += unitPrice * item.Quantity;
            if (recipe is not null)
            {
                blueprintProfit += ManufacturingProfit(item, recipe, priceMap) * item.Quantity;
            }
        }

        var cost = contract.Price;
        var value = blueprintValue + blueprintProfit + otherValue;
        var diff = PriceDiff(value, cost);

        return new BlueprintExchangeMetricsResult(
            MarketValue: value,
            BlueprintValue: blueprintValue,
            ManufacturingProfit: blueprintProfit,
            OtherValue: otherValue,
            BlueprintCount: blueprintCount,
            PricedItems: priced,
            UnpricedItems: missing,
            TotalQuantity: TotalQuantity(itemList),
            VolumeM3: contract.Volume,
            RemainingSeconds: RemainingSeconds(contract.DateExpired, now),
            EntryCost: cost,
            PriceDiff: diff.Diff,
            DiffPercent: diff.Percent,
            Status: ValueStatus(itemList.Count > 0, priced, missing));
    }

    /// <summary>
    /// 运输合同（v1 <c>courier_metrics</c>）：报酬摊到「每跳」与「每方每跳」。
    /// </summary>
    /// <param name="contract">合同的报酬、抵押、体积、天数与时间字段。</param>
    /// <param name="jumps">
    /// 跳数，由调用方算好传入；null 表示起止点解析不出星系、或用户还没选口径。
    /// 0 与负数同样按「算不出来」处理（两个指标给 <c>null</c>），但**原值照常回传**在
    /// <c>Jumps</c> 里。
    /// </param>
    /// <param name="now">当前时刻，由调用方注入。</param>
    /// <returns>9 个字段，语义与 v1 返回的 dict 一一对应。</returns>
    /// <remarks>
    /// 副作用：无。跳数未知时两个指标都是 <c>null</c>，界面显示「—」，**不拿 0 兜底**：
    /// 0 ISK/跳 与「算不出来」是两码事，兜底会把一条好路线排在末尾，看起来像不值得跑。
    /// <c>IskPerJumpM3</c> 是**真正的比较基准** —— 只比每跳 ISK 会偏向小体积合同，
    /// 但同样的跳数拉 1000 方比拉 1 方费力得多。体积 ≤ 0 时它给 <c>null</c>（除零不成立）；
    /// 抵押 ≤ 0 时 <c>RewardToCollateral</c> 给 <c>null</c>。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="contract"/> 为 null。</exception>
    public static CourierMetricsResult CourierMetrics(Contract contract, int? jumps, DateTimeOffset now)
    {
        ArgumentNullException.ThrowIfNull(contract);

        var jumpCount = jumps.GetValueOrDefault();
        var usable = jumps is not null && jumpCount > 0;
        var perJump = usable ? contract.Reward / jumpCount : (double?)null;
        var perJumpM3 = usable && contract.Volume > 0
            ? contract.Reward / (jumpCount * contract.Volume)
            : (double?)null;
        var rewardToCollateral = contract.Collateral > 0
            ? contract.Reward / contract.Collateral
            : (double?)null;

        return new CourierMetricsResult(
            Reward: contract.Reward,
            Collateral: contract.Collateral,
            VolumeM3: contract.Volume,
            DaysToComplete: contract.DaysToComplete,
            Jumps: jumps,
            IskPerJump: perJump,
            IskPerJumpM3: perJumpM3,
            RewardToCollateral: rewardToCollateral,
            RemainingSeconds: RemainingSeconds(contract.DateExpired, now));
    }

    /// <summary>把「有物品 / 有价 / 缺价」折成 4 个状态码之一（v1 <c>_value_status</c>）。</summary>
    /// <param name="hasItems">合同里是否有物品。</param>
    /// <param name="priced">有价的物品数。</param>
    /// <param name="missing">缺价的物品数。</param>
    /// <returns>判定顺序：没物品 → 全缺价 → 部分缺价 → 全有价。</returns>
    /// <remarks>副作用：无。</remarks>
    private static string ValueStatus(bool hasItems, int priced, int missing)
    {
        if (!hasItems)
        {
            return StatusNoItems;
        }

        if (priced == 0)
        {
            return StatusNoPrice;
        }

        return missing != 0 ? StatusPartialPrice : StatusOk;
    }

    /// <summary>把入参序列固化成只读列表（v1 对同一序列枚举两次，这里只枚举一次）。</summary>
    /// <param name="items">物品序列，已是列表时原样复用。</param>
    /// <returns>可重复枚举的列表。</returns>
    /// <remarks>副作用：无。仅读取。</remarks>
    private static IReadOnlyList<ContractItem> Materialize(IEnumerable<ContractItem> items)
        => items as IReadOnlyList<ContractItem> ?? items.ToList();
}

/// <summary>
/// 一张合同（v1 的 <c>Contract = Mapping[str, Any]</c>）：判定只读这 7 个字段，
/// 其余（contract_id / 地点 / 签发者 …）不进判定层。
/// </summary>
/// <param name="Price">合同标价 / 拍卖的当前出价；v1 的「键缺失」口径折叠为 0。</param>
/// <param name="Buyout">拍卖的一口价；0 表示没有一口价（此时按 <paramref name="Price"/> 算到手成本）。</param>
/// <param name="Reward">运输报酬。</param>
/// <param name="Collateral">运输抵押；0 表示不需要抵押，报酬抵押比因此无定义。</param>
/// <param name="Volume">体积（m³）。</param>
/// <param name="DaysToComplete">运输合同的天数上限。</param>
/// <param name="DateExpired">过期时间（ESI 原始 ISO 字符串）；null 或解析不出时剩余时间给 null。</param>
/// <remarks>
/// v1 对每个数值字段都写 <c>float(contract.get(键) or 0)</c>：键缺失、None、0 三者等价。
/// 强类型入参下前两种不可达，因此字段用非空类型、默认 0，语义与 v1 完全一致。
/// </remarks>
public sealed record Contract(
    double Price = 0,
    double Buyout = 0,
    double Reward = 0,
    double Collateral = 0,
    double Volume = 0,
    int DaysToComplete = 0,
    string? DateExpired = null);

/// <summary>
/// 合同里的一件物品（v1 的 <c>Item = Mapping[str, Any]</c> 中参与判定的 5 个字段）。
/// </summary>
/// <param name="TypeId">物品 type_id；缺失按 0（v1 <c>int(it.get("type_id") or 0)</c>）。</param>
/// <param name="Quantity">数量；缺失按 0。用 <see cref="long"/>：v1 的 Python int 无上限。</param>
/// <param name="IsBlueprintCopy">是否蓝图拷贝（v1 对 <c>is_blueprint_copy</c> 的真值判断）；原图恒为 false。</param>
/// <param name="Runs">BPC 的作业数；null、0、负数都按 1（v1 <c>max(1, int(runs or 1))</c>）。原图忽略此值。</param>
/// <param name="MaterialEfficiency">
/// 材料效率 ME 等级；null 按 0。计算时夹到 0–10，单一定义处见
/// <see cref="ManufacturingFormulas.CalcMaterialForRuns"/>。
/// </param>
public readonly record struct ContractItem(
    int TypeId,
    long Quantity = 0,
    bool IsBlueprintCopy = false,
    int? Runs = null,
    int? MaterialEfficiency = null);

/// <summary>
/// 价格表 <c>type_id → 单价</c>（v1 的 <c>PriceMap = Mapping[int, float]</c>）。
/// **查不到键就是「缺价」**，与「单价 ≤ 0」一样不得当成 0 计入合计（三态语义的入口）。
/// </summary>
/// <remarks>
/// 只读包装，不复制调用的字典；副作用：无。
/// </remarks>
public sealed class PriceMap
{
    private readonly IReadOnlyDictionary<int, double> _unitPrices;

    /// <summary>用一份现成的字典构造。</summary>
    /// <param name="unitPrices">type_id → 单价；由调用方持有，构造后不应再改。</param>
    /// <exception cref="ArgumentNullException"><paramref name="unitPrices"/> 为 null。</exception>
    public PriceMap(IReadOnlyDictionary<int, double> unitPrices)
    {
        ArgumentNullException.ThrowIfNull(unitPrices);
        _unitPrices = unitPrices;
    }

    /// <summary>空表 —— 所有物品都按缺价处理（v1 的 <c>{}</c>）。</summary>
    public static PriceMap Empty { get; } = new(new Dictionary<int, double>());

    /// <summary>条目数（含 0 与负价条目，与 v1 的 <c>len(price_map)</c> 一致）。</summary>
    public int Count => _unitPrices.Count;

    /// <summary>查单价。</summary>
    /// <param name="typeId">物品 type_id。</param>
    /// <param name="unitPrice">查到的单价；返回 false 时无意义。</param>
    /// <returns>
    /// 表里有这个键就 true —— 值可能是 0 或负数，由调用方按缺价处理（v1 的 <c>unit is None</c>
    /// 只覆盖「查不到」，<c>unit &lt;= 0</c> 是第二道判据）；没有这个键返回 false，即 v1 的 <c>None</c>。
    /// </returns>
    /// <remarks>副作用：无。纯查表，不夹取、不改写。</remarks>
    public bool TryGetUnitPrice(int typeId, out double unitPrice)
        => _unitPrices.TryGetValue(typeId, out unitPrice);
}

/// <summary>
/// 一份蓝图配方（v1 里由 <c>services/contract_service._recipes_for</c> 组出的 dict）。
/// </summary>
/// <param name="ProductTypeId">产物 type_id；缺失按 0（这种残缺配方查不到产物价，制造利润必为 0）。</param>
/// <param name="OutputQty">单次作业的产物数量；0 按 1（v1 <c>int(recipe.get("output_qty") or 1)</c>），负数原样参与。</param>
/// <param name="Materials">
/// 材料明细 <c>(材料 type_id, ME 折算前的整批基础量)</c>；null 等同 v1 的 <c>recipe.get("materials") or ()</c>，
/// 即空序列。
/// </param>
public sealed record BlueprintRecipe(
    int ProductTypeId,
    int OutputQty = 1,
    IReadOnlyList<(int MaterialTypeId, int BaseQuantity)>? Materials = null);

/// <summary>
/// 内容物市价汇总（v1 <c>market_value</c> 返回的三元组）。
/// </summary>
/// <param name="Total">有价物品的 Σ(单价 × 数量)；缺价物品**不计入** —— 不是按 0 计入：数值上等价，
/// 语义上却是「没有数据」而不是「一文不值」。</param>
/// <param name="Priced">有价的物品条数。</param>
/// <param name="Missing">缺价的物品条数 —— **单独计数**，界面据此提示「N 项未计入」。</param>
public readonly record struct MarketValueResult(double Total, int Priced, int Missing);

/// <summary>
/// 价差与价差百分比（v1 <c>price_diff</c> 返回的二元组）。
/// </summary>
/// <param name="Diff">市价 − 成本；负值表示买贵了。任一入参为 null 时也是 null。</param>
/// <param name="Percent">价差 ÷ 成本 × 100；成本 ≤ 0 时为 null（算不出百分比，也不能给 ∞）。</param>
public readonly record struct PriceDiffResult(double? Diff, double? Percent);

/// <summary>
/// 拍卖判定结果（v1 <c>auction_metrics</c> 返回的 dict，13 个字段逐项对应）。
/// </summary>
/// <param name="MarketValue">内容物市价（缺价物品不计入）。</param>
/// <param name="PricedItems">有价的物品条数。</param>
/// <param name="UnpricedItems">缺价的物品条数。</param>
/// <param name="TotalQuantity">物品数量合计。</param>
/// <param name="VolumeM3">合同体积（m³）。</param>
/// <param name="RemainingSeconds">距过期秒数；解析不出为 null。</param>
/// <param name="Status"><see cref="ContractAnalysis.StatusOk"/> 等 4 个状态码之一。</param>
/// <param name="Buyout">一口价原值（0 表示没有一口价）。</param>
/// <param name="CurrentBid">当前出价原值；按一口价成交时仍给出供参考。</param>
/// <param name="EntryCost">实际用来比较的到手成本：一口价优先，否则当前出价。</param>
/// <param name="EntryKind"><see cref="ContractAnalysis.EntryKindBuyout"/> 或 <see cref="ContractAnalysis.EntryKindBid"/>。</param>
/// <param name="PriceDiff">市价 − 到手成本。</param>
/// <param name="DiffPercent">价差百分比；成本 ≤ 0 时为 null。</param>
public sealed record AuctionMetricsResult(
    double MarketValue,
    int PricedItems,
    int UnpricedItems,
    long TotalQuantity,
    double VolumeM3,
    long? RemainingSeconds,
    string Status,
    double Buyout,
    double CurrentBid,
    double EntryCost,
    string EntryKind,
    double? PriceDiff,
    double? DiffPercent);

/// <summary>
/// 物品交换判定结果（v1 <c>exchange_metrics</c> 返回的 dict，10 个字段逐项对应）。
/// </summary>
/// <param name="MarketValue">内容物市价（缺价物品不计入）。</param>
/// <param name="PricedItems">有价的物品条数。</param>
/// <param name="UnpricedItems">缺价的物品条数。</param>
/// <param name="TotalQuantity">物品数量合计。</param>
/// <param name="VolumeM3">合同体积（m³）。</param>
/// <param name="RemainingSeconds">距过期秒数；解析不出为 null。</param>
/// <param name="Status"><see cref="ContractAnalysis.StatusOk"/> 等 4 个状态码之一。</param>
/// <param name="EntryCost">合同标价。</param>
/// <param name="PriceDiff">市价 − 标价。</param>
/// <param name="DiffPercent">价差百分比；标价 ≤ 0 时为 null。</param>
public sealed record ExchangeMetricsResult(
    double MarketValue,
    int PricedItems,
    int UnpricedItems,
    long TotalQuantity,
    double VolumeM3,
    long? RemainingSeconds,
    string Status,
    double EntryCost,
    double? PriceDiff,
    double? DiffPercent);

/// <summary>
/// 含蓝图合同判定结果（v1 <c>blueprint_exchange_metrics</c> 返回的 dict，14 个字段逐项对应）。
/// </summary>
/// <param name="MarketValue">合同总价值 = 蓝图市价 + 制造利润 + 其余物品市价。</param>
/// <param name="BlueprintValue">有价蓝图本身的市价合计。</param>
/// <param name="ManufacturingProfit">有配方的蓝图按作业数折算的制造利润合计（与蓝图市价分开给）。</param>
/// <param name="OtherValue">非蓝图物品的市价合计。</param>
/// <param name="BlueprintCount">被认成蓝图的物品条数（只数**有价**的）。</param>
/// <param name="PricedItems">有价的物品条数。</param>
/// <param name="UnpricedItems">缺价的物品条数。</param>
/// <param name="TotalQuantity">物品数量合计。</param>
/// <param name="VolumeM3">合同体积（m³）。</param>
/// <param name="RemainingSeconds">距过期秒数；解析不出为 null。</param>
/// <param name="EntryCost">合同标价。</param>
/// <param name="PriceDiff">合同总价值 − 标价。</param>
/// <param name="DiffPercent">价差百分比；标价 ≤ 0 时为 null。</param>
/// <param name="Status"><see cref="ContractAnalysis.StatusOk"/> 等 4 个状态码之一。</param>
public sealed record BlueprintExchangeMetricsResult(
    double MarketValue,
    double BlueprintValue,
    double ManufacturingProfit,
    double OtherValue,
    int BlueprintCount,
    int PricedItems,
    int UnpricedItems,
    long TotalQuantity,
    double VolumeM3,
    long? RemainingSeconds,
    double EntryCost,
    double? PriceDiff,
    double? DiffPercent,
    string Status);

/// <summary>
/// 运输合同判定结果（v1 <c>courier_metrics</c> 返回的 dict，9 个字段逐项对应）。
/// </summary>
/// <param name="Reward">报酬原值。</param>
/// <param name="Collateral">抵押原值。</param>
/// <param name="VolumeM3">体积（m³）。</param>
/// <param name="DaysToComplete">天数上限。</param>
/// <param name="Jumps">跳数原值；null 表示没算 / 算不出。</param>
/// <param name="IskPerJump">每跳 ISK；跳数未知或 ≤ 0 时为 null（**不拿 0 兜底**）。</param>
/// <param name="IskPerJumpM3">每方每跳 ISK，真正的比较基准；跳数未知或体积 ≤ 0 时为 null。</param>
/// <param name="RewardToCollateral">报酬 ÷ 抵押（风险回报比）；抵押 ≤ 0 时为 null。</param>
/// <param name="RemainingSeconds">距过期秒数；解析不出为 null。</param>
public sealed record CourierMetricsResult(
    double Reward,
    double Collateral,
    double VolumeM3,
    int DaysToComplete,
    int? Jumps,
    double? IskPerJump,
    double? IskPerJumpM3,
    double? RewardToCollateral,
    long? RemainingSeconds);
