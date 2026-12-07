using System.Net;
using System.Security.Cryptography;
using System.Text;
using Eve.Application.Esi;
using Eve.Domain.Security;

namespace Eve.Infrastructure.Esi;

/// <summary>用 <see cref="HttpListener"/> 实现本地回调的 OAuth 授权流程。</summary>
/// <remarks>
/// <para>安全要点（每条都对应一个真实的攻击面）：</para>
/// <list type="bullet">
/// <item><description>**只监听 127.0.0.1**：绑 <c>+</c> 或 <c>*</c> 等于把授权码暴露给局域网。</description></item>
/// <item><description>**校验 state**：不校验的话，任何人都能构造一个带自己 code 的回调打进来，
/// 把**他的**角色绑到**你的**程序里。</description></item>
/// <item><description>**只接受一次**：收到有效回调就立刻停监听，避免重放。</description></item>
/// </list>
/// <para>
/// 回调地址用 <c>localhost</c> 而监听绑 <c>127.0.0.1</c>：CCP 的白名单按主机名匹配，
/// 填 <c>127.0.0.1</c> 会被拒；但监听必须绑回环 IP。两件事分开做。
/// </para>
/// </remarks>
public sealed class EsiLoginFlow : IEsiLoginFlow, IDisposable
{
    private readonly EsiLoginOptions _options;
    private readonly IEsiOAuth _oauth;
    private HttpListener? _listener;

    /// <summary>创建流程。</summary>
    /// <param name="options">授权配置。</param>
    /// <param name="oauth">OAuth 客户端（用于换码）。</param>
    public EsiLoginFlow(EsiLoginOptions options, IEsiOAuth oauth)
    {
        ArgumentNullException.ThrowIfNull(options);
        ArgumentNullException.ThrowIfNull(oauth);
        _options = options;
        _oauth = oauth;
    }

    /// <inheritdoc />
    public Task<EsiLoginAttempt> BeginAsync(CancellationToken cancellationToken = default)
    {
        if (!_options.IsConfigured)
        {
            throw new EsiAuthException("尚未配置 ESI 应用的 client id，无法登录。");
        }

        cancellationToken.ThrowIfCancellationRequested();

        Abort();

        var pkce = EsiAuth.CreatePkcePair();
        var state = EsiAuth.Base64UrlEncode(RandomNumberGenerator.GetBytes(16));

        _listener = new HttpListener();

        // 只绑回环。绑 `+` 或 `*` 等于把授权码摊给整个局域网。
        _listener.Prefixes.Add($"http://127.0.0.1:{_options.CallbackPort}/");
        try
        {
            _listener.Start();
        }
        catch (HttpListenerException ex)
        {
            _listener = null;
            throw new EsiAuthException(
                $"无法监听本地端口 {_options.CallbackPort}，可能被别的程序占用了。",
                ex);
        }

        var url = BuildAuthorizeUrl(
            _options.ClientId, _options.CallbackUrl, pkce.Challenge, state, _options.Scopes);
        return Task.FromResult(new EsiLoginAttempt(url, state, pkce.Verifier));
    }

    /// <inheritdoc />
    public async Task<EsiToken> WaitForCallbackAsync(
        EsiLoginAttempt attempt,
        CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(attempt);

        var listener = _listener
            ?? throw new EsiAuthException("尚未调用 BeginAsync。");

        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        timeout.CancelAfter(_options.Timeout);

        HttpListenerContext context;
        try
        {
            context = await listener.GetContextAsync().WaitAsync(timeout.Token).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (!cancellationToken.IsCancellationRequested)
        {
            throw new EsiAuthException($"等待授权超时（{_options.Timeout.TotalMinutes:0} 分钟）。请重新登录。");
        }

        try
        {
            var query = context.Request.QueryString;
            var code = query["code"];
            var returnedState = query["state"];
            var error = query["error"];

            if (!string.IsNullOrEmpty(error))
            {
                Respond(context, "授权被拒绝", $"EVE 返回：{WebUtility.HtmlEncode(error)}。可以关闭此页面。");
                throw new EsiAuthException($"授权被拒绝：{error}");
            }

            // state 不符一律丢弃：否则别人能把**他的**角色绑到**你的**程序里。
            if (!string.Equals(returnedState, attempt.State, StringComparison.Ordinal))
            {
                Respond(context, "授权校验失败", "state 不匹配，本次授权已作废。可以关闭此页面。");
                throw new EsiAuthException("授权回调的 state 不匹配，已拒绝。");
            }

            if (string.IsNullOrEmpty(code))
            {
                Respond(context, "授权失败", "没有收到授权码。可以关闭此页面。");
                throw new EsiAuthException("授权回调里没有 code。");
            }

            Respond(context, "授权成功", "已收到授权，可以关闭此页面并回到 EVE 商人助手。");

            return await _oauth.ExchangeCodeAsync(code, attempt.CodeVerifier, cancellationToken)
                .ConfigureAwait(false);
        }
        finally
        {
            // 收到任何一次回调就停：避免重放，也把端口还回去。
            Abort();
        }
    }

    /// <inheritdoc />
    public void Abort()
    {
        try
        {
            _listener?.Stop();
            _listener?.Close();
        }
        catch (ObjectDisposedException)
        {
            // 已经关过了。
        }
        finally
        {
            _listener = null;
        }
    }

    /// <inheritdoc />
    public void Dispose() => Abort();

    /// <summary>拼授权页地址。</summary>
    /// <param name="clientId">client id。</param>
    /// <param name="redirectUri">回调地址。</param>
    /// <param name="codeChallenge">PKCE challenge。</param>
    /// <param name="state">防 CSRF 的 state。</param>
    /// <param name="scopes">要申请的权限；空集合表示不申请（只用于测试）。</param>
    /// <returns>完整 URL。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string BuildAuthorizeUrl(
        string clientId,
        string redirectUri,
        string codeChallenge,
        string state,
        IReadOnlyList<string>? scopes = null)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(clientId);

        var scope = scopes is null || scopes.Count == 0 ? string.Empty : string.Join(' ', scopes);

        var query = string.Join('&',
            $"response_type=code",
            $"client_id={Uri.EscapeDataString(clientId)}",
            $"redirect_uri={Uri.EscapeDataString(redirectUri)}",
            $"scope={Uri.EscapeDataString(scope)}",
            $"code_challenge={Uri.EscapeDataString(codeChallenge)}",
            "code_challenge_method=S256",
            $"state={Uri.EscapeDataString(state)}");

        return $"{EsiLoginOptions.AuthorizeEndpoint}?{query}";
    }

    /// <summary>给浏览器回一个可读的结果页。</summary>
    /// <remarks>
    /// 用拼接而不是内插原始字符串：CSS 里的大括号与 C# 的 <c>{{</c> 转义规则冲突，
    /// 写成原始字符串可读性反而更差。
    /// </remarks>
    private static void Respond(HttpListenerContext context, string title, string message)
    {
        const string Style =
            "body{font-family:system-ui;background:#1a1d23;color:#e6e6e6;display:flex;"
            + "align-items:center;justify-content:center;height:100vh;margin:0}"
            + "div{text-align:center}h1{font-size:20px;font-weight:600}p{color:#9aa0a6}";

        var html = "<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>"
            + WebUtility.HtmlEncode(title)
            + "</title><style>"
            + Style
            + "</style></head><body><div><h1>"
            + WebUtility.HtmlEncode(title)
            + "</h1><p>"
            + WebUtility.HtmlEncode(message)
            + "</p></div></body></html>";

        var bytes = Encoding.UTF8.GetBytes(html);
        context.Response.ContentType = "text/html; charset=utf-8";
        context.Response.ContentLength64 = bytes.Length;
        context.Response.OutputStream.Write(bytes, 0, bytes.Length);
        context.Response.Close();
    }
}
