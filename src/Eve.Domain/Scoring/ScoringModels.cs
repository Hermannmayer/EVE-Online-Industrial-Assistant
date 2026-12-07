namespace Eve.Domain.Scoring;

/// <summary>
/// 单条制造/反应材料。名称已在应用层解析好，单价由 <see cref="IPriceProvider"/> 提供。
/// </summary>
/// <param name="TypeId">材料类型 ID（SDE typeID）。</param>
/// <param name="Name">材料显示名，已在应用层查好，领域层不再访问数据库。</param>
/// <param name="BaseQty">蓝图基础材料量（SDE 值，ME0 口径）。</param>
/// <param name="Wastefactor">蓝图浪费因子，随蓝图一并取出，参与材料数量口径。</param>
/// <remarks>不可变值对象，可安全作为字典键或缓存键使用。</remarks>
public sealed record Material(int TypeId, string Name, int BaseQty, int Wastefactor);

/// <summary>
/// 已从数据库取出的蓝图 + 材料清单（材料名称已解析）。
/// </summary>
/// <param name="ProductTypeId">产出物类型 ID。</param>
/// <param name="BlueprintTypeId">蓝图类型 ID。</param>
/// <param name="ProdQty">单次作业产出数量（蓝图产出口径，可能大于 1）。</param>
/// <param name="BaseTime">基础生产时间（秒，未计技能与设施加成）。</param>
/// <param name="Materials">材料清单，顺序即蓝图原始顺序，计算与展示都依赖该顺序保持稳定。</param>
/// <remarks>不可变值对象；<paramref name="Materials"/> 只读视图，构造后不应再被外部修改。</remarks>
public sealed record BlueprintRecipe(
    int ProductTypeId,
    int BlueprintTypeId,
    int ProdQty,
    int BaseTime,
    IReadOnlyList<Material> Materials);

/// <summary>
/// 价格 / 成交量 / 成本指数访问端口。领域纯函数只依赖本接口，不依赖具体实现。
/// </summary>
/// <remarks>
/// 对应 v1 <c>domain/ports.py</c> 的 <c>PriceProvider</c> 协议；由应用层适配器实现，
/// 领域层不感知 SQLite、缓存与 ESI。实现方允许返回 <c>null</c> 表示「缺价」，
/// 调用方必须自行处理缺价，不得默认成 0。
/// </remarks>
public interface IPriceProvider
{
    /// <summary>
    /// 取指定价格类型的单价。
    /// </summary>
    /// <param name="typeId">物品类型 ID。</param>
    /// <param name="priceType">价格类型键（如买价 / 卖价 / 调整价），取值由应用层约定。</param>
    /// <param name="hub">贸易枢纽名；<c>null</c> 表示使用实现方的默认枢纽。</param>
    /// <returns>单价；缺价时返回 <c>null</c>。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    double? GetPrice(int typeId, string priceType, string? hub = null);

    /// <summary>
    /// 取指定口径的成交量。
    /// </summary>
    /// <param name="typeId">物品类型 ID。</param>
    /// <param name="volType">成交量口径，默认 <c>"total"</c>。</param>
    /// <param name="hub">贸易枢纽名；<c>null</c> 表示使用实现方的默认枢纽。</param>
    /// <returns>成交量；无数据时按 0 处理。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    int GetVolume(int typeId, string volType = "total", string? hub = null);

    /// <summary>
    /// 取星系工业成本指数（SCI）。
    /// </summary>
    /// <param name="systemId">星系 ID；<c>null</c> 表示使用实现方的默认星系。</param>
    /// <param name="activity">工业活动键，默认 <c>"manufacturing"</c>。</param>
    /// <param name="hub">贸易枢纽名，默认 <c>"Jita"</c>，用于缺省星系推断。</param>
    /// <returns>成本指数（0.0–1.0 量级的比例值）。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    double GetSystemCostIndex(int? systemId, string activity = "manufacturing", string hub = "Jita");

    /// <summary>
    /// 取物品的调整价（用于估算就业费用与资产价值）。
    /// </summary>
    /// <param name="typeId">物品类型 ID。</param>
    /// <returns>调整价；缺价时返回 <c>null</c>。</returns>
    /// <remarks>纯查询，无副作用。</remarks>
    double? GetAdjustedPrice(int typeId);
}
