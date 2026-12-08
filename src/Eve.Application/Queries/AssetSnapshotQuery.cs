namespace Eve.Application.Queries;

/// <summary>某一天的资产快照。</summary>
/// <param name="Date">日期（YYYY-MM-DD，本地日期）。</param>
/// <param name="Total">总资产 = 库存 + 挂单 + 产线 + 钱包。</param>
/// <param name="Orders">挂单金额（卖单按卖价、买单按买价）。</param>
/// <param name="Inventory">库存材料金额。</param>
/// <param name="LineValue">运行中产线占用的材料价值。</param>
/// <param name="Wallet">钱包余额。</param>
public sealed record AssetSnapshotRow(
    string Date,
    double Total,
    double Orders,
    double Inventory,
    double LineValue,
    double Wallet);

/// <summary>资产快照查询。</summary>
/// <remarks>
/// <para>
/// **四个分项与 total 的关系要保留给用户看**：total 是合计，但「钱在哪」才是用户真正
/// 关心的。只显示 total 会让页面变成一个数字，而四项拆开才能回答「我的钱压在哪」。
/// </para>
/// </remarks>
public interface IAssetSnapshotQuery
{
    /// <summary>取最近 N 天的快照，按日期降序。</summary>
    /// <param name="days">最多取多少天。</param>
    /// <returns>快照行；没有数据时返回空集合。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyList<AssetSnapshotRow> ListRecent(int days = 90);
}
