namespace Eve.Application.Esi;

/// <summary>交互式授权的配置。</summary>
/// <param name="ClientId">开发者应用 client id。</param>
/// <param name="CallbackPort">本地回调监听端口，默认 8721。</param>
/// <param name="Scopes">要申请的权限。</param>
public sealed record EsiLoginOptions(
    string ClientId,
    int CallbackPort,
    IReadOnlyList<string> Scopes)
{
    /// <summary>回调地址。</summary>
    /// <remarks>
    /// **必须用 <c>localhost</c> 而不是 <c>127.0.0.1</c>**：CCP 的授权端点会拒绝后者
    /// （它的重定向 URI 白名单按主机名匹配）。但**监听**仍要绑回环 IP，
    /// 否则等于把授权码暴露在局域网上 —— 这两件事必须分开做。
    /// </remarks>
    public string CallbackUrl => $"http://localhost:{CallbackPort}/callback";

    /// <summary>授权页地址。</summary>
    public const string AuthorizeEndpoint = "https://login.eveonline.com/v2/oauth/authorize";

    /// <summary>等待回调的上限。</summary>
    /// <remarks>
    /// **给到 10 分钟**：EVE 登录带邮箱验证码，收信 + 输码 + 可能的二次验证很容易超过 3 分钟。
    /// 超时太短的后果不是「慢」，而是用户输完码却跳到一个已经关掉的端口 ——
    /// 那是很难解释给他听的失败。
    /// </remarks>
    public TimeSpan Timeout { get; init; } = TimeSpan.FromMinutes(10);

    /// <summary>是否已配置可登录。</summary>
    public bool IsConfigured => !string.IsNullOrWhiteSpace(ClientId);

    /// <summary>本程序默认申请的权限集合。</summary>
    /// <remarks>
    /// <para>
    /// 只申请真正用到的：多要权限会让用户在授权页看到一堆看不懂的条目，
    /// 而且**刷新时只能传原子集的子集** —— 多传没勾的反倒会失败。
    /// </para>
    /// <para>
    /// **加 scope 的代价**（v1 注释里的原话）：老 token 不会刷新失败（刷新不传 scope，
    /// 拿到的是原子集），而是打新接口时 403 → 用户要重新授权一次；
    /// 且**必须先在开发者门户勾选**，否则授权直接 <c>invalid_scope</c>，代码侧无解。
    /// </para>
    /// </remarks>
    public static IReadOnlyList<string> DefaultScopes { get; } =
    [
        "esi-assets.read_assets.v1",
        "esi-assets.read_corporation_assets.v1",
        "esi-skills.read_skills.v1",
        "esi-skills.read_skillqueue.v1",
        "esi-clones.read_implants.v1",
        "esi-wallet.read_character_wallet.v1",
        "esi-markets.read_character_orders.v1",
    ];
}

/// <summary>一次授权尝试的中间状态。</summary>
/// <param name="AuthorizeUrl">要打开的授权页地址。</param>
/// <param name="State">防 CSRF 的随机 state。</param>
/// <param name="CodeVerifier">PKCE verifier，换令牌时要用。</param>
public sealed record EsiLoginAttempt(string AuthorizeUrl, string State, string CodeVerifier);

/// <summary>按当前配置造 <see cref="EsiLoginOptions"/> 的工厂。</summary>
/// <remarks>
/// 单独抽出来是因为 client id 会在设置页被改：授权流程若在构造时就吃掉一个固定值，
/// 用户改完 client id 还得重启程序才生效。
/// </remarks>
public interface IEsiLoginOptionsFactory
{
    /// <summary>用当前的 client id 造一份配置。</summary>
    /// <returns>授权配置。</returns>
    /// <remarks>纯读取，无副作用。</remarks>
    EsiLoginOptions Create();

    /// <summary>等待回调的上限。</summary>
    TimeSpan Timeout { get; }
}

/// <summary>交互式 OAuth 授权流程。</summary>
/// <remarks>
/// <para>
/// 分两步是刻意的：<see cref="BeginAsync"/> 立刻返回授权地址（让 UI 能马上打开浏览器），
/// <see cref="WaitForCallbackAsync"/> 才阻塞等回调。合成一个方法的话，
/// 调用方在浏览器还没打开前就已经卡住了。
/// </para>
/// </remarks>
public interface IEsiLoginFlow
{
    /// <summary>开始一次授权：起回调服务器、生成 PKCE 与 state、返回授权地址。</summary>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>本次尝试的中间状态。</returns>
    /// <remarks>副作用：绑定本地端口。</remarks>
    Task<EsiLoginAttempt> BeginAsync(CancellationToken cancellationToken = default);

    /// <summary>等待用户在浏览器里完成授权，换回令牌。</summary>
    /// <param name="attempt">来自 <see cref="BeginAsync"/> 的尝试。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>已授权角色的令牌。</returns>
    /// <remarks>副作用：收 HTTP 请求、调 token 端点。超时或 state 不符都抛异常。</remarks>
    Task<EsiToken> WaitForCallbackAsync(
        EsiLoginAttempt attempt,
        CancellationToken cancellationToken = default);

    /// <summary>结束本次尝试并释放端口。</summary>
    /// <remarks>副作用：停止监听。失败或取消后都要调，否则端口一直被占着。</remarks>
    void Abort();
}
