namespace Eve.Application.Esi;

/// <summary>已授权角色的令牌仓储。</summary>
/// <remarks>
/// <para>
/// **落盘必须加密**：v1 的 <c>esi_tokens.refresh_token</c> 与 <c>access_token</c> 是明文列，
/// 这是本次重构要消灭的隐患之一。实现必须经 <c>ISecretProtector</c> 加密后再写，
/// 加密不可用时**抛出而不是降级成明文**。
/// </para>
/// <para>
/// **令牌轮换**：刷新响应里的 refresh_token 可能与旧值不同。
/// <see cref="SaveAsync"/> 必须无条件整份覆盖，不能「只在为空时写入」。
/// </para>
/// </remarks>
public interface IEsiTokenStore
{
    /// <summary>列出全部已授权角色。</summary>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>令牌列表，按角色名排序；没有时为空集合。</returns>
    /// <remarks>解密失败的条目会被跳过（不抛异常），并计入 <see cref="GetUnreadableCount"/>。</remarks>
    Task<IReadOnlyList<EsiToken>> ListAsync(CancellationToken cancellationToken = default);

    /// <summary>读取最近一次解密失败的条目数量，用于提示用户「N 个角色需要重新授权」。</summary>
    /// <returns>解不开的条数。</returns>
    /// <remarks>纯读取，无副作用。</remarks>
    int GetUnreadableCount();

    /// <summary>写入或更新一个角色的令牌（整份覆盖）。</summary>
    /// <param name="token">要保存的令牌。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <remarks>副作用：写 user 库。加密不可用时抛出 <see cref="PlatformNotSupportedException"/>。</remarks>
    Task SaveAsync(EsiToken token, CancellationToken cancellationToken = default);

    /// <summary>删除一个角色的令牌（授权被撤销时调用）。</summary>
    /// <param name="characterId">角色 id。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>是否删除了行。</returns>
    /// <remarks>副作用：写 user 库。留着失效的行只会让每次刷新都失败。</remarks>
    Task<bool> DeleteAsync(int characterId, CancellationToken cancellationToken = default);
}
