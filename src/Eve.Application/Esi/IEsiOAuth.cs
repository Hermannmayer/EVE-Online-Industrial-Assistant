using Eve.Domain.Security;

namespace Eve.Application.Esi;

/// <summary>一个已授权角色的令牌（内存表示，<b>内存里是明文</b>，落盘由实现负责加密）。</summary>
/// <param name="CharacterId">角色 id。</param>
/// <param name="CharacterName">角色名。</param>
/// <param name="RefreshToken">刷新令牌。</param>
/// <param name="AccessToken">访问令牌；尚未取到时为 null。</param>
/// <param name="AccessExpiresAt">访问令牌到期时刻；未知为 null。</param>
public sealed record EsiToken(
    int CharacterId,
    string CharacterName,
    string RefreshToken,
    string? AccessToken,
    DateTimeOffset? AccessExpiresAt);

/// <summary>ESI OAuth 的客户端。实现负责真正的 HTTP 往返。</summary>
/// <remarks>
/// <para>
/// **令牌轮换**：CCP 会在刷新响应里返回<b>新的</b> refresh_token（可能与提交的不同）。
/// 每次刷新后必须原样保存响应里的那个——只留第一次的迟早失效，用户就得重新授权。
/// 这是 v1 注释里专门写下的坑，接口契约里也钉住：
/// <see cref="RefreshAsync"/> 的返回值就是<b>应当被保存</b>的那一份。
/// </para>
/// </remarks>
public interface IEsiOAuth
{
    /// <summary>用 refresh token 换新的一对令牌。</summary>
    /// <param name="refreshToken">当前 refresh token。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>刷新后的令牌；调用方**必须**把它整份保存回去。</returns>
    /// <remarks>副作用：发起 HTTP 请求。失败抛 <see cref="EsiAuthException"/>。</remarks>
    Task<EsiToken> RefreshAsync(string refreshToken, CancellationToken cancellationToken = default);

    /// <summary>用授权码换取第一对令牌。</summary>
    /// <param name="code">回调里拿到的授权码。</param>
    /// <param name="codeVerifier">发起授权时生成的 PKCE verifier。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>新授权的令牌。</returns>
    /// <remarks>副作用：发起 HTTP 请求。失败抛 <see cref="EsiAuthException"/>。</remarks>
    Task<EsiToken> ExchangeCodeAsync(
        string code,
        string codeVerifier,
        CancellationToken cancellationToken = default);
}

/// <summary>ESI 授权/刷新失败。</summary>
/// <remarks>
/// 单独立一个异常类型而不是复用 HttpRequestException：调用方需要区分
/// 「令牌失效要重新授权」与「网络暂时不通」。前者要清掉本地令牌并提示用户，
/// 后者重试即可 —— 混在一起就只能给用户看一段英文错误。
/// </remarks>
public sealed class EsiAuthException : Exception
{
    /// <summary>创建异常。</summary>
    /// <param name="message">错误说明。</param>
    public EsiAuthException(string message) : base(message) { }

    /// <summary>创建带内部异常的异常。</summary>
    /// <param name="message">错误说明。</param>
    /// <param name="innerException">内部异常。</param>
    public EsiAuthException(string message, Exception innerException)
        : base(message, innerException) { }

    /// <summary>是否应视为「授权已被撤销」，即本地令牌应当删除。</summary>
    /// <remarks>由实现按 OAuth 错误码设置（<c>invalid_grant</c> 等）。</remarks>
    public bool IsRevoked { get; init; }
}
