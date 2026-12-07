using Eve.Application.Esi;
using Eve.Domain.Security;

namespace Eve.Application.Esi;

/// <summary>带令牌自动刷新的 ESI 调用入口。</summary>
/// <remarks>
/// <para>
/// 把「刷新令牌 → 重试一次 → 仍失败则判定授权被撤销」这套流程封装起来，
/// 让业务代码只说「我要这个角色的资产」，不必每次都写一遍刷新逻辑。
/// </para>
/// <para>
/// **只重试一次**：401 刷完还是 401 就是真的不能用了（用户撤销、令牌被吊销）。
/// 再重试只会把一次授权失败变成一串请求。
/// </para>
/// </remarks>
public interface IEsiSession
{
    /// <summary>为某个角色调用 ESI 端点，必要时自动刷新令牌。</summary>
    /// <param name="characterId">角色 id。</param>
    /// <param name="relativeUrl">相对路径。</param>
    /// <param name="scopeHint">403 时要提示的权限名。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <typeparam name="T">响应类型。</typeparam>
    /// <returns>反序列化结果。</returns>
    /// <remarks>
    /// 副作用：可能发起两次 HTTP（刷新 + 重试），并**回写刷新后的令牌**（令牌轮换）。
    /// 授权被撤销时抛 <see cref="EsiAuthException"/>（IsRevoked=true）并删除本地令牌。
    /// </remarks>
    Task<T?> GetAsync<T>(
        int characterId,
        string relativeUrl,
        string scopeHint,
        CancellationToken cancellationToken = default);
}

/// <summary>实现 <see cref="IEsiSession"/> 所需的三件事。</summary>
/// <remarks>
/// 拆成接口而不是把实现塞进来：这样 Presentation 层能直接测「401 之后有没有刷新」，
/// 而不必启动真的 HTTP 服务器。
/// </remarks>
public interface IEsiSessionDependencies
{
    /// <summary>按角色取令牌；没有返回 null。</summary>
    /// <param name="characterId">角色 id。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>令牌或 null。</returns>
    Task<EsiToken?> FindAsync(int characterId, CancellationToken cancellationToken = default);

    /// <summary>保存刷新后的令牌（**必须整份覆盖**，令牌会轮换）。</summary>
    /// <param name="token">刷新后的令牌。</param>
    /// <param name="cancellationToken">取消标记。</param>
    Task SaveAsync(EsiToken token, CancellationToken cancellationToken = default);

    /// <summary>删除令牌（授权被撤销时）。</summary>
    /// <param name="characterId">角色 id。</param>
    /// <param name="cancellationToken">取消标记。</param>
    Task DeleteAsync(int characterId, CancellationToken cancellationToken = default);
}
