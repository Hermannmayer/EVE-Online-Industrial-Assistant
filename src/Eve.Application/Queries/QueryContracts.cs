namespace Eve.Application.Queries;

/// <summary>物品摘要（用于搜索与详情）。</summary>
/// <param name="TypeId">类型 ID。</param>
/// <param name="ZhName">中文名。</param>
/// <param name="EnName">英文名。</param>
/// <param name="GroupId">分组 ID。</param>
/// <param name="ZhGroupName">分组中文名。</param>
/// <param name="CategoryId">分类 ID。</param>
/// <param name="ZhCategoryName">分类中文名。</param>
/// <param name="Volume">单件体积（m³）；缺失为 null 而不是 0。</param>
public sealed record ItemSummary(
    int TypeId,
    string? ZhName,
    string? EnName,
    int? GroupId,
    string? ZhGroupName,
    int? CategoryId,
    string? ZhCategoryName,
    double? Volume);

/// <summary>物品查询。</summary>
/// <remarks>实现必须是只读的；接口不暴露任何写操作。</remarks>
public interface IItemQuery
{
    /// <summary>按名称模糊搜索。</summary>
    /// <param name="keyword">关键字，同时匹配中英文名；空白表示不过滤。</param>
    /// <param name="limit">最多返回条数。</param>
    /// <returns>匹配的物品，按类型 ID 升序；无匹配返回空集合（不返回 null）。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    IReadOnlyList<ItemSummary> SearchByName(string? keyword, int limit);

    /// <summary>按类型 ID 取单个物品。</summary>
    /// <param name="typeId">类型 ID。</param>
    /// <returns>物品；不存在时返回 null。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    ItemSummary? Find(int typeId);
}

/// <summary>市场行情一行。</summary>
/// <param name="TypeId">类型 ID。</param>
/// <param name="RegionId">区域 ID。</param>
/// <param name="BuyPrice">最高买价；无买盘为 null。</param>
/// <param name="SellPrice">最低卖价；无卖盘为 null。</param>
/// <param name="AdjustedPrice">
/// 官方调整价；**列值为 0 或缺失时为 null**。
/// </param>
/// <remarks>
/// 0 与 null 的区分很重要：<c>adjusted_price</c> 列在很多物品上是 0（真实数据里 87,728 行只有
/// 9,523 行大于 0）。v1 的仓库层用 <c>WHERE adjusted_price &gt; 0</c> 查询，没有行就返回 None，
/// 评分层据此**整项回退到市价 EIV**。若这里把 0 当成有效值，EIV 会被算成 0、安装费归零，
/// 利润虚高。
/// </remarks>
/// <param name="BuyVolume">买盘总量。</param>
/// <param name="SellVolume">卖盘总量。</param>
/// <param name="SellPriceReliable">卖价可信度三态；null 表示根本没有卖价。</param>
/// <param name="FetchTime">抓取时间。</param>
public sealed record MarketPriceRow(
    int TypeId,
    int RegionId,
    double? BuyPrice,
    double? SellPrice,
    double? AdjustedPrice,
    long BuyVolume,
    long SellVolume,
    bool? SellPriceReliable,
    DateTimeOffset FetchTime);

/// <summary>市场行情查询。</summary>
public interface IMarketPriceQuery
{
    /// <summary>取一批物品在某区域的行情。</summary>
    /// <param name="typeIds">类型 ID 集合。</param>
    /// <param name="regionId">区域 ID。</param>
    /// <returns>行情行，缺失的物品不会出现在结果里。</returns>
    /// <remarks>纯查询，无副作用。缺价以 null 表达，**绝不用 0 冒充**。</remarks>
    IReadOnlyList<MarketPriceRow> GetMany(IReadOnlyCollection<int> typeIds, int regionId);

    /// <summary>取单个物品在某区域的行情。</summary>
    /// <param name="typeId">类型 ID。</param>
    /// <param name="regionId">区域 ID。</param>
    /// <returns>行情；没有记录时返回 null。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    MarketPriceRow? Find(int typeId, int regionId);
}

/// <summary>蓝图产出条目。</summary>
public sealed record BlueprintProductRow(int BlueprintTypeId, string Activity, int ProductTypeId, int Quantity, double? Probability);

/// <summary>蓝图材料条目。</summary>
public sealed record BlueprintMaterialRow(int BlueprintTypeId, string Activity, int MaterialTypeId, int Quantity, int Wastefactor);

/// <summary>蓝图活动条目（时间与生产上限）。</summary>
public sealed record BlueprintActivityRow(int BlueprintTypeId, string Activity, int Time, int? MaxProductionLimit);

/// <summary>一个蓝图的完整配方。</summary>
/// <param name="Product">产出条目。</param>
/// <param name="Activity">活动条目；缺失为 null。</param>
/// <param name="Materials">材料清单，按材料类型 ID 升序。</param>
public sealed record BlueprintRecipeRow(
    BlueprintProductRow Product,
    BlueprintActivityRow? Activity,
    IReadOnlyList<BlueprintMaterialRow> Materials);

/// <summary>蓝图配方查询。</summary>
public interface IBlueprintQuery
{
    /// <summary>按产出物反查制造配方。</summary>
    /// <param name="productTypeId">产出物类型 ID。</param>
    /// <param name="activity">活动类型，默认 manufacturing。</param>
    /// <returns>配方；没有蓝图时返回 null。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    BlueprintRecipeRow? FindByProduct(int productTypeId, string activity = "manufacturing");
}
