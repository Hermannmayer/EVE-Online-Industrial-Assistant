namespace Eve.Application.Esi;

/// <summary>ESI 应用凭据。</summary>
/// <param name="ClientId">开发者应用（公共客户端）的 client id。</param>
/// <remarks>
/// <para>
/// **公共客户端不需要 client secret**，PKCE 就是用来替代它的。
/// 所以这里只有一个字段，不要加 secret —— 加了就得考虑怎么加密存它，
/// 而公共客户端的整个设计就是不给你这个负担。
/// </para>
/// <para>
/// client id 不是机密（它会出现在用户浏览器的授权 URL 里），可以随程序分发；
/// 所以放在配置里而不是加密存储里。
/// </para>
/// </remarks>
public sealed record EsiClientCredentials(string ClientId)
{
    /// <summary>是否有可用的 client id。</summary>
    /// <remarks>空串/空白都算没有 —— 没配置时应当提示用户去设置页填，而不是发一个注定失败的请求。</remarks>
    public bool IsConfigured => !string.IsNullOrWhiteSpace(ClientId);
}
