using System.Net.Http.Headers;
using System.Text.Json;
using Eve.Application.Esi;
using Eve.Domain.Security;

namespace Eve.Infrastructure.Esi;

/// <summary>CCP 的 OAuth 端点配置。</summary>
/// <param name="ClientId">应用 client id。</param>
/// <param name="TokenEndpoint">token 端点，默认 <c>https://login.eveonline.com/v2/oauth/token</c>。</param>
public sealed record EsiOAuthOptions(
    string ClientId,
    string TokenEndpoint = "https://login.eveonline.com/v2/oauth/token");

/// <summary>用 <see cref="HttpClient"/> 实现 ESI 的 OAuth 往返。</summary>
/// <remarks>
/// <para>失败分类（接口契约要求的那个区分）：</para>
/// <list type="bullet">
/// <item><description><c>invalid_grant</c> → <see cref="EsiAuthException.IsRevoked"/> = true：
/// 授权已被用户撤销或 refresh token 作废，本地令牌应当删掉并提示重新授权。</description></item>
/// <item><description>其余 OAuth 错误与网络异常 → IsRevoked = false：可以重试。</description></item>
/// </list>
/// <para>
/// **令牌轮换**：响应里的 refresh_token 可能和提交的不同，返回值就是应当被保存的那一份。
/// 调用方若忘了保存，用户过一段时间就得重新授权 —— 这是 v1 注释里专门警告过的坑。
/// </para>
/// </remarks>
public sealed class EsiOAuthClient : IEsiOAuth
{
    private readonly HttpClient _http;
    private readonly EsiOAuthOptions _options;

    /// <summary>创建客户端。</summary>
    /// <param name="http">HTTP 客户端。</param>
    /// <param name="options">端点与 client id 配置。</param>
    public EsiOAuthClient(HttpClient http, EsiOAuthOptions options)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(options);
        _http = http;
        _options = options;
    }

    /// <inheritdoc />
    public async Task<EsiToken> RefreshAsync(
        string refreshToken,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(refreshToken);

        var form = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["grant_type"] = "refresh_token",
            ["refresh_token"] = refreshToken,
        };

        return await PostAsync(form, cancellationToken).ConfigureAwait(false);
    }

    /// <inheritdoc />
    public async Task<EsiToken> ExchangeCodeAsync(
        string code,
        string codeVerifier,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(code);
        ArgumentException.ThrowIfNullOrWhiteSpace(codeVerifier);

        var form = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["grant_type"] = "authorization_code",
            ["code"] = code,
            ["code_verifier"] = codeVerifier,
        };

        return await PostAsync(form, cancellationToken).ConfigureAwait(false);
    }

    private async Task<EsiToken> PostAsync(
        Dictionary<string, string> form,
        CancellationToken cancellationToken)
    {
        form["client_id"] = _options.ClientId;

        using var request = new HttpRequestMessage(HttpMethod.Post, _options.TokenEndpoint)
        {
            Content = new FormUrlEncodedContent(form),
        };
        request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));

        HttpResponseMessage response;
        try
        {
            response = await _http.SendAsync(request, cancellationToken).ConfigureAwait(false);
        }
        catch (HttpRequestException ex)
        {
            throw new EsiAuthException("无法连接 ESI 的授权端点。", ex);
        }
        catch (TaskCanceledException ex) when (!cancellationToken.IsCancellationRequested)
        {
            // 超时（而非用户取消）：可重试，不算撤销。
            throw new EsiAuthException("ESI 授权请求超时。", ex);
        }

        using (response)
        {
            var body = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);

            if (!response.IsSuccessStatusCode)
            {
                throw BuildFailure(body);
            }

            return ParseToken(body);
        }
    }

    /// <summary>把 OAuth 错误响应转成异常，并判定是否属于「授权已撤销」。</summary>
    private static EsiAuthException BuildFailure(string body)
    {
        string? error = null;
        try
        {
            using var document = JsonDocument.Parse(body);
            if (document.RootElement.TryGetProperty("error", out var element))
            {
                error = element.GetString();
            }
        }
        catch (JsonException)
        {
            // 响应不是 JSON（网关错误页等）：当作通用失败，下面走可重试分支。
        }

        // invalid_grant 是 OAuth 的「这个 refresh token 不能用了」：
        // 用户撤了授权、或令牌被轮换后旧值失效。这种必须清本地令牌。
        var revoked = string.Equals(error, "invalid_grant", StringComparison.Ordinal);

        return new EsiAuthException(
            error is null ? "ESI 授权失败。" : $"ESI 授权失败：{error}")
        {
            IsRevoked = revoked,
        };
    }

    private static EsiToken ParseToken(string body)
    {
        using var document = JsonDocument.Parse(body);
        var root = document.RootElement;

        var accessToken = root.TryGetProperty("access_token", out var access) ? access.GetString() : null;
        var refreshToken = root.TryGetProperty("refresh_token", out var refresh) ? refresh.GetString() : null;

        if (string.IsNullOrWhiteSpace(accessToken) || string.IsNullOrWhiteSpace(refreshToken))
        {
            throw new EsiAuthException("ESI 返回的令牌响应缺少 access_token 或 refresh_token。");
        }

        // 到期时刻优先用 expires_in（秒）；缺省时按 20 分钟估 —— 这是 CCP 的默认有效期。
        var expiresIn = root.TryGetProperty("expires_in", out var expires) && expires.TryGetInt32(out var seconds)
            ? seconds
            : 1200;

        var character = EsiAuth.ParseCharacter(accessToken);

        return new EsiToken(
            character.CharacterId,
            character.CharacterName,
            refreshToken,
            accessToken,
            DateTimeOffset.UtcNow.AddSeconds(expiresIn));
    }
}
