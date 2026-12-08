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
}
