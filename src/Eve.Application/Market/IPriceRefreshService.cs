namespace Eve.Application.Market;

/// <summary>一次价格刷新的结果。</summary>
/// <param name="Updated">写入的行数。</param>
/// <param name="Adjusted">其中 adjusted_price &gt; 0 的条数。</param>
/// <param name="Fallback">adjusted 为 0、用 average 兜底的条数。</param>
/// <param name="Skipped">因两侧都没有有效价而跳过的条数。</param>
public sealed record PriceRefreshResult(int Updated, int Adjusted, int Fallback, int Skipped);

/// <summary>刷新市场基础价格。</summary>
/// <remarks>
/// <para>
/// **这是 v2 缺失的 P0 能力**：在此之没有任何代码写 <c>mkt.market_prices</c>，
/// 也就是说界面上所有 ISK 数字都来自导入时的快照，会**静默过期**
/// （旧价格看起来完全正常，只是不再是真的）。
/// </para>
/// <para>
/// 口径照搬 v1 的 fetch_baseline_prices：
/// ESI 的 <c>/markets/prices/</c> 一次请求拿全服价格。
/// <c>adjusted_price</c> 是 CCP 用于工业作业成本（EIV）的估值，**可为零**
/// （2026-10 实测约 47% 为 0）。所以它只进 adjusted 列；
/// 写 sell_price 时用「adjusted&gt;0 就用 adjusted，否则退回 average」——
/// **绝不写 0**，否则下游的可信度判定会把「有价」误判成「无价」。
/// </para>
/// </remarks>
public interface IPriceRefreshService
{
    /// <summary>拉取并写入基础价格。</summary>
    /// <param name="regionId">写入哪个星域（默认吉他）。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>刷新结果；网络失败时返回全 0。</returns>
    /// <remarks>副作用：写 mkt.market_prices 与 mkt.price_history 的当日行。</remarks>
    Task<PriceRefreshResult> RefreshAsync(int regionId = 10000002, CancellationToken cancellationToken = default);

    /// <summary>拉取区域订单簿并算出每件物品的买卖价（深度价）。</summary>
    /// <param name="regionId">星域 id（默认吉他）。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>刷新结果。</returns>
    /// <remarks>
    /// <para>
    /// **这是盘口价的唯一正确来源**。/markets/prices/ 给的 average_price 是成交均价、
    /// adjusted_price 是工业估值，两者都不是「现在能买到的价」。
    /// 真实的买卖价只能从订单簿算。
    /// </para>
    /// <para>
    /// 深度价算法由 <c>MarketDepth.DepthPrice</c> 负责（已与 v1 对拍 942 项 0 差异），
    /// 本方法只负责拉取、聚合与写库。
    /// </para>
    /// <para>
    /// 网络开销大（吉他约 419 页 / 42 万条订单），是用户显式触发的操作，不在启动时跑。
    /// </para>
    /// </remarks>
    Task<OrderBookRefreshResult> RefreshOrderBookAsync(int regionId = 10000002, CancellationToken cancellationToken = default);
}

/// <summary>一次订单簿刷新的结果。</summary>
/// <param name="Pages">成功拉取的页数。</param>
/// <param name="Orders">订单总数。</param>
/// <param name="Items">写入的物品数。</param>
/// <param name="Error">失败原因；成功时为 null。</param>
public sealed record OrderBookRefreshResult(int Pages, int Orders, int Items, string? Error);
