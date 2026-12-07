namespace Eve.Application.Esi;

/// <summary>调用 ESI 业务端点失败的原因。</summary>
public enum EsiFailure
{
    /// <summary>网络不通或超时：可重试。</summary>
    Network,

    /// <summary>401：访问令牌失效，刷新后重试；刷新仍失败就是授权被撤销。</summary>
    Unauthorized,

    /// <summary>403：令牌有效但缺 scope。**必须提示用户去开发者门户勾选对应权限**，重试无用。</summary>
    MissingScope,

    /// <summary>429：被限流。实现应已按 Retry-After 退避重试过。</summary>
    RateLimited,

    /// <summary>其他 HTTP 错误或响应格式不符。</summary>
    Server,
}

/// <summary>ESI 业务调用失败。</summary>
/// <remarks>
/// <para>
/// 为什么不用一个布尔或 null 表示失败：**这几种失败的正确处置完全不同**。
/// </para>
/// <list type="bullet">
/// <item><description>401 → 刷新令牌后重试；仍 401 则清本地令牌、提示重新授权。</description></item>
/// <item><description>403 → 重试无用，必须让用户去开发者门户勾 scope 并重新授权。</description></item>
/// <item><description>429 → 等一会儿重试。</description></item>
/// <item><description>Network → 重试。</description></item>
/// </list>
/// <para>
/// 混成一个「失败」就只能给用户看一段英文，而 v1 为此专门分了三类。
/// </para>
/// </remarks>
public sealed class EsiRequestException : Exception
{
    /// <summary>创建异常。</summary>
    /// <param name="failure">失败原因。</param>
    /// <param name="message">给用户看的说明。</param>
    /// <param name="scopeHint">缺 scope 时该勾选的权限名（仅 <see cref="EsiFailure.MissingScope"/> 有意义）。</param>
    public EsiRequestException(EsiFailure failure, string message, string? scopeHint = null)
        : base(message)
    {
        Failure = failure;
        ScopeHint = scopeHint;
    }

    /// <summary>创建带内部异常的异常。</summary>
    /// <param name="failure">失败原因。</param>
    /// <param name="message">给用户看的说明。</param>
    /// <param name="innerException">内部异常。</param>
    public EsiRequestException(EsiFailure failure, string message, Exception innerException)
        : base(message, innerException)
    {
        Failure = failure;
    }

    /// <summary>失败原因。</summary>
    public EsiFailure Failure { get; }

    /// <summary>缺 scope 时该勾选的权限名。</summary>
    /// <remarks>
    /// **必须按接口传**：写死一个通用提示的话，钱包/挂单 403 时会把用户引去勾错的权限，
    /// 怎么试都不成功。这是 v1 注释里的原话。
    /// </remarks>
    public string? ScopeHint { get; }
}

/// <summary>带令牌调用 ESI 业务端点的客户端。</summary>
public interface IEsiApi
{
    /// <summary>GET 一个 ESI 端点并反序列化成 <typeparamref name="T"/>。</summary>
    /// <param name="relativeUrl">相对路径，如 <c>characters/123/wallet/</c>。</param>
    /// <param name="accessToken">访问令牌。</param>
    /// <param name="scopeHint">失败于 403 时要提示用户勾选的权限名。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <typeparam name="T">响应类型。</typeparam>
    /// <returns>反序列化结果；响应体为空时返回 default。</returns>
    /// <remarks>
    /// 副作用：发起 HTTP 请求。429 会按 Retry-After 退避重试一次。
    /// 其余失败抛 <see cref="EsiRequestException"/>。
    /// </remarks>
    Task<T?> GetAsync<T>(
        string relativeUrl,
        string accessToken,
        string scopeHint,
        CancellationToken cancellationToken = default);
}
