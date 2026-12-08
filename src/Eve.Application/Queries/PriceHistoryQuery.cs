using Eve.Domain.Analytics;

namespace Eve.Application.Queries;

/// <summary>历史行情查询（<c>mkt.price_history</c>）。</summary>
/// <remarks>
/// <para>
/// 返回的是 <see cref="PriceHistoryPoint"/>，可以直接交给领域层的
/// <see cref="MarketAnalyzer"/> 做趋势/波动/流动性分析 —— 那条链路已经与 v1 对拍过
/// 942 项（0 差异），这里只负责取数，不重复实现任何口径。
/// </para>
/// </remarks>
public interface IPriceHistoryQuery
{
    /// <summary>取某个物品在星域最近 N 天的历史，**按日期升序**。</summary>
    /// <param name="typeId">类型 id。</param>
    /// <param name="regionId">星域 id。</param>
    /// <param name="days">最多取多少天（按最近日期倒推）。</param>
    /// <returns>历史点，日期升序；没有数据时返回空集合。</returns>
    /// <remarks>
    /// **顺序必须升序**：<see cref="MarketAnalyzer"/> 的斜率与涨跌幅都按「先→后」计算，
    /// 传降序会得到反号的斜率（涨看成跌），而且不会报错。
    /// 纯查询，无副作用。
    /// </remarks>
    IReadOnlyList<PriceHistoryPoint> ListRecent(int typeId, int regionId, int days = 30);
}
