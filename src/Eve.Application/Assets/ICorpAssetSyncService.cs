using Eve.Domain.Assets;

namespace Eve.Application.Assets;

/// <summary>资产来源：个人机库还是军团机库。</summary>
/// <param name="IsCorporation">true 表示军团资产。</param>
/// <param name="OwnerId">归属 id：个人时角色 id，军团时军团 id。</param>
/// <param name="OwnerName">归属名，用于机库命名。</param>
public readonly record struct AssetSource(bool IsCorporation, long OwnerId, string OwnerName);

/// <summary>军团资产同步。</summary>
/// <remarks>
/// <para>
/// **为什么军团机库是刚需**：很多小作坊玩家自己建军团，材料放在军团机库里，
/// 在几个账号之间转移。如果只同步个人机库，这类玩家的军团库存永远显示为 0，
/// 表现为「明明有料却说缺料」—— 这种 bug 极难归因，因为界面上看不出少了什么。
/// </para>
/// <para>
/// 军团资产端点需要 <c>esi-assets.read_corporation_assets.v1</c>，
/// 且**只有军团内有对应角色权限的角色**才能读到。权限不足时返回 403，
/// 这时应当明确告诉用户「你的角色在军团里没有查看资产的权限」，
/// 而不是静默显示 0。
/// </para>
/// </remarks>
public interface ICorpAssetSyncService
{
    /// <summary>同步一个军团的资产。</summary>
    /// <param name="corporationId">军团 id。</param>
    /// <param name="actingCharacterId">用哪个角色的令牌去读（需要有军团资产权限）。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>同步结果。</returns>
    /// <remarks>副作用：写 user 库中名字带「军团·」前缀的机库。</remarks>
    Task<AssetSyncResult> SyncAsync(
        long corporationId,
        int actingCharacterId,
        CancellationToken cancellationToken = default);
}

/// <summary>军团机库的命名规则。</summary>
/// <remarks>
/// 与个人 ESI 机库（<c>ESI·</c> 前缀）分开：两者的清空/写入互不影响，
/// 而且用户一眼能看出这一仓是个人还是军团来的。
/// </remarks>
public static class CorpHangarNaming
{
    /// <summary>军团机库的名字前缀。</summary>
    public const string Prefix = "军团·";

    /// <summary>是否为军团归属的机库。</summary>
    /// <param name="name">机库名。</param>
    /// <returns>是否以 <see cref="Prefix"/> 开头。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static bool IsCorpOwned(string? name)
        => name is not null && name.StartsWith(Prefix, StringComparison.Ordinal);

    /// <summary>由军团 id 与位置 id 生成机库名。</summary>
    /// <param name="corporationId">军团 id。</param>
    /// <param name="locationId">位置 id。</param>
    /// <returns>形如 <c>军团·123·空间站 60003760</c> 的名字。</returns>
    /// <remarks>
    /// 名字里带上军团 id 是必须的：同一个人可能在多个军团，
    /// 不带 id 的话两个军团的同一空间站会撞成同一个机库、互相覆盖。
    /// 纯函数，无副作用。
    /// </remarks>
    public static string ForLocation(long corporationId, long locationId)
        => $"{Prefix}{corporationId}·{AssetMapper.MapLocation(locationId).SuggestedName}";
}
