namespace Eve.Application.Queries;

/// <summary>关注列表的一行。</summary>
/// <param name="Id">关注项 id。</param>
/// <param name="TypeId">物品类型 ID。</param>
/// <param name="ItemName">物品名。</param>
/// <param name="RegionId">关注的市场区域。</param>
/// <param name="Note">备注。</param>
/// <param name="ThresholdBuy">买入价预警阈值；未设置为 null。</param>
/// <param name="ThresholdSell">卖出价预警阈值；未设置为 null。</param>
/// <param name="LastBuyPrice">上次记录的买价；无数据为 null。</param>
/// <param name="LastSellPrice">上次记录的卖价；无数据为 null。</param>
/// <param name="AddedPrice">加入关注时的市价；当时无价则为 null。</param>
/// <param name="CreatedAt">加入时间。</param>
public sealed record WatchlistRow(
    long Id,
    int TypeId,
    string? ItemName,
    int RegionId,
    string? Note,
    double? ThresholdBuy,
    double? ThresholdSell,
    double? LastBuyPrice,
    double? LastSellPrice,
    double? AddedPrice,
    string? CreatedAt);

/// <summary>市场关注列表查询。</summary>
/// <remarks>
/// 数据在 user.watchlist_items（v1 的表结构，v2 沿用不改）。
/// </remarks>
public interface IWatchlistQuery
{
    /// <summary>取全部关注项。</summary>
    /// <returns>关注行，按加入时间倒序；没有数据时返回空集合。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyList<WatchlistRow> ListAll();
}

/// <summary>关注列表的写入。</summary>
public interface IWatchlistRepository
{
    /// <summary>加入关注。</summary>
    /// <param name="typeId">物品类型 ID。</param>
    /// <param name="regionId">区域 ID。</param>
    /// <param name="note">备注。</param>
    /// <returns>新行 id；失败返回 null。</returns>
    /// <remarks>
    /// 副作用：向 user.watchlist_items 插一行。
    /// <c>added_price</c> 取**加入那一刻的 Jita 卖价**（与关注的 region 无关，
    /// 因为它的语义是「加入时的市价锚点」）；取不到就写 NULL，不拿 0 冒充。
    /// </remarks>
    long? Add(int typeId, int regionId, string? note);

    /// <summary>移除关注。</summary>
    /// <param name="id">关注项 id。</param>
    /// <returns>是否真的删掉了。</returns>
    /// <remarks>副作用：删除 user.watchlist_items 的一行。</remarks>
    bool Remove(long id);

    /// <summary>设置买卖价预警阈值。</summary>
    /// <param name="id">关注项 id。</param>
    /// <param name="buy">买入阈值；null 表示清除。</param>
    /// <param name="sell">卖出阈值；null 表示清除。</param>
    /// <returns>是否有行被改动。</returns>
    /// <remarks>副作用：更新 user.watchlist_items 的两列。</remarks>
    bool SetThresholds(long id, double? buy, double? sell);
}

