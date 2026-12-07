using Eve.Domain.Assets;

namespace Eve.Application.Assets;

/// <summary>一次资产同步的结果。</summary>
/// <param name="CharacterId">角色 id。</param>
/// <param name="Received">ESI 返回的条目总数。</param>
/// <param name="Included">被计入库存的条目数。</param>
/// <param name="HangarsTouched">涉及的机库数量。</param>
/// <param name="Skipped">按规则跳过的条目数。</param>
/// <param name="SkippedReasons">跳过原因分类计数，供界面解释「为什么比游戏里少」。</param>
public sealed record AssetSyncResult(
    int CharacterId,
    int Received,
    int Included,
    int HangarsTouched,
    int Skipped,
    IReadOnlyDictionary<string, int> SkippedReasons);

/// <summary>把 ESI 资产写进本地库存。</summary>
/// <remarks>
/// <para>
/// **这是 v2 新增的能力**（v1 的库存是手工录入的，没有 ESI 资产同步）。
/// 因此设计上要特别小心「不能把用户手工录的数据搞乱」。规则：
/// </para>
/// <list type="bullet">
/// <item><description>只写 ESI 归属的机库（按位置 id 生成），**绝不动手工创建的机库**。</description></item>
/// <item><description>同一次同步内先清空该机库的行再写，避免旧资产残留（卖了的东西还显示在库存里）。</description></item>
/// <item><description>整个同步在一个事务里：中途失败不留半份数据。</description></item>
/// </list>
/// </remarks>
public interface IAssetSyncService
{
    /// <summary>同步一个角色的资产到本地库存。</summary>
    /// <param name="characterId">角色 id。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>同步结果。</returns>
    /// <remarks>副作用：写 user 库的 hangars / inventory_items。</remarks>
    Task<AssetSyncResult> SyncAsync(int characterId, CancellationToken cancellationToken = default);
}

/// <summary>ESI 机库的归属标记：哪些机库是「ESI 同步来的」。</summary>
/// <remarks>
/// 用一个固定的名字前缀区分。更严谨的做法是给 hangars 表加一列，
/// 但那要改 v1 的表结构 —— 用户明确要求数据不错乱，能不改表就不改。
/// 前缀法的代价是用户手动把机库改成这个前缀会被误认，
/// 权衡之下可接受（正常用户不会起名叫「ESI·…」）。
/// </remarks>
public static class EsiHangarNaming
{
    /// <summary>ESI 同步机库的名字前缀。</summary>
    public const string Prefix = "ESI·";

    /// <summary>是否为 ESI 归属的机库。</summary>
    /// <param name="name">机库名。</param>
    /// <returns>是否以 <see cref="Prefix"/> 开头。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static bool IsEsiOwned(string? name)
        => name is not null && name.StartsWith(Prefix, StringComparison.Ordinal);

    /// <summary>由位置 id 生成机库名。</summary>
    /// <param name="locationId">ESI 位置 id。</param>
    /// <returns>形如 <c>ESI·空间站 60003760</c> 的名字。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string ForLocation(long locationId)
        => Prefix + AssetMapper.MapLocation(locationId).SuggestedName;
}
