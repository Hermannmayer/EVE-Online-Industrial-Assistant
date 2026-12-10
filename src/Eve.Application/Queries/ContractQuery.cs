using Eve.Domain.Contracts;

namespace Eve.Application.Queries;

/// <summary>合同列表的一行（已算好判定）。</summary>
/// <param name="ContractId">合同 id。</param>
/// <param name="Type">合同类型：auction / item_exchange / courier。</param>
/// <param name="Title">标题。</param>
/// <param name="Price">标价。</param>
/// <param name="MarketValue">内容物市价。</param>
/// <param name="Status">可信度状态。</param>
/// <param name="PricedItems">有价种数。</param>
/// <param name="MissingItems">缺价种数。</param>
/// <param name="ItemsFetched">是否已拉取过物品明细。</param>
/// <param name="Volume">体积（m³）。</param>
/// <param name="DateExpired">到期时间（原样字符串）。</param>
/// <param name="Diff">价差。</param>
/// <param name="DiffPercent">价差百分比。</param>
/// <param name="Reward">运输报酬（仅 courier）。</param>
/// <param name="Collateral">押金（仅 courier）。</param>
/// <param name="StartSystemId">起点星系（站点映射得到；玩家建筑为空）。</param>
/// <param name="EndSystemId">终点星系。</param>
/// <param name="Jumps">最短跳数；无路线时为 null。</param>
/// <param name="RewardPerJump">每跳报酬 = 报酬 / max(1, 跳数)。</param>
/// <param name="StartSystemName">起点星系名。</param>
/// <param name="EndSystemName">终点星系名。</param>
public sealed record ContractRow(
    long ContractId,
    string? Type,
    string? Title,
    double Price,
    double MarketValue,
    ContractValueStatus Status,
    int PricedItems,
    int MissingItems,
    bool ItemsFetched,
    double Volume,
    string? DateExpired,
    double? Diff,
    double? DiffPercent,
    double? Reward = null,
    double? Collateral = null,
    int? StartSystemId = null,
    int? EndSystemId = null,
    int? Jumps = null,
    double? RewardPerJump = null,
    string? StartSystemName = null,
    string? EndSystemName = null);

/// <summary>合同市场查询。</summary>
/// <remarks>
/// 数据在 mkt.public_contracts / mkt.contract_items（v1 的表结构，v2 沿用不改）。
/// </remarks>
public interface IContractQuery
{
    /// <summary>按条件查询合同。</summary>
    /// <param name="contractType">合同类型；null 表示全部。</param>
    /// <param name="minDiff">最小价差过滤；null 表示不过滤。</param>
    /// <param name="limit">上限。</param>
    /// <returns>合同行，按价差降序（无价差的排最后）。</returns>
    /// <remarks>
    /// **筛选下推到 SQL**：先筛再 LIMIT。若「取前 N 条再本地筛」，
    /// 真正想看的合同会被挡在 N 之外 —— v1 的注释专门强调过这一点。
    /// 纯查询，无副作用。
    /// </remarks>
    IReadOnlyList<ContractRow> List(string? contractType, double? minDiff, int limit);
}

