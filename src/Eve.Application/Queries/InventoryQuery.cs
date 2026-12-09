namespace Eve.Application.Queries;

/// <summary>库存列表的一行：机库里的物品 + 规划占用情况。</summary>
/// <param name="HangarId">机库 id。</param>
/// <param name="HangarName">机库名。</param>
/// <param name="TypeId">物品类型 ID。</param>
/// <param name="ItemName">物品名。</param>
/// <param name="Quantity">库存数量。</param>
/// <param name="CostPrice">单个成本记录；未记录为 null。</param>
public sealed record InventoryRow(
    long Id,
    long HangarId,
    string? HangarName,
    int TypeId,
    string? ItemName,
    long Quantity,
    double? CostPrice);

/// <summary>库存查询。</summary>
public interface IInventoryQuery
{
    /// <summary>取全部库存，按机库、物品名排序。</summary>
    /// <returns>库存行；没有数据时返回空集合。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyList<InventoryRow> ListAll();
}
