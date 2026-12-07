using Eve.Application.Esi;

namespace Eve.Infrastructure.Esi;

/// <summary>带自动刷新的 ESI 会话实现。</summary>
/// <remarks>
/// <para>流程（与 v1 的 worker 一致）：</para>
/// <list type="number">
/// <item><description>取令牌；快过期就先刷新。</description></item>
/// <item><description>调端点；401 则刷新后**重试一次**。</description></item>
/// <item><description>刷新本身失败且属于「授权撤销」→ 删本地令牌、抛给调用方提示重新授权。</description></item>
/// </list>
/// <para>
/// 每次刷新成功都**立刻回写**：令牌会轮换，不存新的过一阵就得重新授权。
/// </para>
/// </remarks>
public sealed class EsiSession : IEsiSession
{
    /// <summary>提前多久判定需要刷新。与 <see cref="Eve.Domain.Security.EsiAuth.NeedsRefresh"/> 一致。</summary>
    private static readonly TimeSpan RefreshAhead = TimeSpan.FromSeconds(60);

    private readonly IEsiApi _api;
    private readonly IEsiOAuth _oauth;
    private readonly IEsiSessionDependencies _dependencies;
    private readonly TimeProvider _time;

    /// <summary>创建会话。</summary>
    /// <param name="api">业务端点客户端。</param>
    /// <param name="oauth">OAuth 客户端。</param>
    /// <param name="dependencies">令牌读写。</param>
    /// <param name="time">时间源，便于测试。</param>
    public EsiSession(
        IEsiApi api,
        IEsiOAuth oauth,
        IEsiSessionDependencies dependencies,
        TimeProvider? time = null)
    {
        ArgumentNullException.ThrowIfNull(api);
        ArgumentNullException.ThrowIfNull(oauth);
        ArgumentNullException.ThrowIfNull(dependencies);
        _api = api;
        _oauth = oauth;
        _dependencies = dependencies;
        _time = time ?? TimeProvider.System;
    }

    /// <inheritdoc />
    public async Task<T?> GetAsync<T>(
        int characterId,
        string relativeUrl,
        string scopeHint,
        CancellationToken cancellationToken = default)
    {
        var token = await _dependencies.FindAsync(characterId, cancellationToken).ConfigureAwait(false)
            ?? throw new EsiAuthException($"角色 {characterId} 尚未授权。");

        // 快过期就先刷新，省掉一次必然 401 的往返。
        if (token.AccessToken is null
            || Eve.Domain.Security.EsiAuth.NeedsRefresh(token.AccessExpiresAt, _time.GetUtcNow()))
        {
            token = await RefreshAsync(token, cancellationToken).ConfigureAwait(false);
        }

        try
        {
            return await _api.GetAsync<T>(relativeUrl, token.AccessToken!, scopeHint, cancellationToken)
                .ConfigureAwait(false);
        }
        catch (EsiRequestException ex) when (ex.Failure == EsiFailure.Unauthorized)
        {
            // 本地判过期不准（时钟漂移、服务端提前吊销）→ 真刷新一次再试。
            token = await RefreshAsync(token, cancellationToken).ConfigureAwait(false);

            return await _api.GetAsync<T>(relativeUrl, token.AccessToken!, scopeHint, cancellationToken)
                .ConfigureAwait(false);
        }
    }

    /// <summary>刷新并立即回写；授权被撤销时删本地令牌。</summary>
    private async Task<EsiToken> RefreshAsync(EsiToken token, CancellationToken cancellationToken)
    {
        EsiToken refreshed;
        try
        {
            refreshed = await _oauth.RefreshAsync(token.RefreshToken, cancellationToken).ConfigureAwait(false);
        }
        catch (EsiAuthException ex) when (ex.IsRevoked)
        {
            // 留着这行只会让以后每次刷新都失败，还会让界面一直显示一个用不了的角色。
            await _dependencies.DeleteAsync(token.CharacterId, cancellationToken).ConfigureAwait(false);
            throw;
        }

        // 令牌会轮换：响应里的 refresh_token 可能与提交的不同，必须整份回写。
        await _dependencies.SaveAsync(refreshed, cancellationToken).ConfigureAwait(false);
        return refreshed;
    }
}
