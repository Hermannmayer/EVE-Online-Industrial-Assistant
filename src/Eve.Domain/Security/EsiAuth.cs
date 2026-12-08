using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace Eve.Domain.Security;

/// <summary>PKCE 的一对值：授权时提交 challenge，换令牌时提交 verifier。</summary>
/// <param name="Verifier">code_verifier：43–128 字符的 URL 安全随机串。</param>
/// <param name="Challenge">code_challenge：verifier 的 SHA-256 的 base64url（无填充）。</param>
public readonly record struct PkcePair(string Verifier, string Challenge);

/// <summary>从 ESI 的 access token（JWT）里解出的角色身份。</summary>
/// <param name="CharacterId">角色 id，取自 <c>sub</c> 段的 <c>CHARACTER:EVE:&lt;id&gt;</c>。</param>
/// <param name="CharacterName">角色名，取自 <c>name</c> 声明；缺失时回退到调用方给的名字。</param>
public readonly record struct EsiCharacter(int CharacterId, string CharacterName);

/// <summary>ESI 的 PKCE 与 JWT 处理——纯函数，无 IO。</summary>
public static class EsiAuth
{
    /// <summary>生成一对 PKCE 值。</summary>
    /// <returns>verifier 与它的 S256 challenge。</returns>
    /// <remarks>
    /// 与官方 PKCE 示例一致：32 字节随机 → base64url 去填充（43 字符）作为 verifier；
    /// challenge = base64url(SHA256(verifier)) 去填充。纯函数（除随机源外无副作用）。
    /// </remarks>
    public static PkcePair CreatePkcePair()
    {
        var verifier = Base64UrlEncode(RandomNumberGenerator.GetBytes(32));
        var challenge = Base64UrlEncode(SHA256.HashData(Encoding.ASCII.GetBytes(verifier)));
        return new PkcePair(verifier, challenge);
    }

    /// <summary>把字节数组编码成 base64url（去掉 <c>=</c> 填充）。</summary>
    /// <param name="bytes">待编码字节。</param>
    /// <returns>URL 安全的 base64 串，不含填充。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string Base64UrlEncode(byte[] bytes)
    {
        ArgumentNullException.ThrowIfNull(bytes);

        return Convert.ToBase64String(bytes)
            .TrimEnd('=')
            .Replace('+', '-')
            .Replace('/', '_');
    }

    /// <summary>从 access token 里解出角色身份，**不验签**。</summary>
    /// <param name="accessToken">ESI 返回的 JWT。</param>
    /// <param name="fallbackId">令牌里取不到 id 时的回退值。</param>
    /// <param name="fallbackName">令牌里取不到名字时的回退值。</param>
    /// <returns>角色 id 与名字。</returns>
    /// <remarks>
    /// <para>
    /// **不验签是安全的**：这个令牌是我们自己刚经 TLS 从 CCP 的 token 端点直接拿到的，
    /// 不存在第三方注入令牌的路径；验签防的是「别人塞给我一个伪造令牌」，那个场景这里不存在。
    /// v1 的注释写明了这一点，这里照抄理由而不是只抄行为。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    /// <exception cref="FormatException">令牌不是合法的三段式 JWT。</exception>
    /// <exception cref="InvalidOperationException">解出的身份不足以确定角色。</exception>
    public static EsiCharacter ParseCharacter(
        string accessToken,
        int? fallbackId = null,
        string? fallbackName = null)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(accessToken);

        var segments = accessToken.Split('.');
        if (segments.Length < 2)
        {
            throw new FormatException("access token 不是三段式 JWT。");
        }

        var payload = segments[1].Replace('-', '+').Replace('_', '/');
        payload = payload.PadRight(payload.Length + ((4 - (payload.Length % 4)) % 4), '=');

        using var document = JsonDocument.Parse(Convert.FromBase64String(payload));
        var root = document.RootElement;

        int? characterId = fallbackId;
        if (root.TryGetProperty("sub", out var subject)
            && subject.GetString() is { } sub
            && sub.StartsWith("CHARACTER:EVE:", StringComparison.Ordinal)
            && int.TryParse(
                sub[(sub.LastIndexOf(':', StringComparison.Ordinal) + 1)..],
                out var parsedId))
        {
            characterId = parsedId;
        }

        var characterName = root.TryGetProperty("name", out var name) ? name.GetString() : null;
        characterName ??= fallbackName;

        if (characterId is null || string.IsNullOrWhiteSpace(characterName))
        {
            throw new InvalidOperationException("无法从令牌里确定角色身份，请重新授权。");
        }

        return new EsiCharacter(characterId.Value, characterName);
    }

    /// <summary>access token 是否已过期（或即将过期）。</summary>
    /// <param name="expiresAt">令牌到期时刻；null 视为已过期。</param>
    /// <param name="now">当前时刻。</param>
    /// <returns>是否需要刷新。</returns>
    /// <remarks>
    /// **提前 60 秒判定过期**（v1 的口径）：网络往返与时钟漂移会让「刚好没过期」的令牌
    /// 在请求到达服务器时已经失效，那种失败用户只看到 401，很难归因。
    /// 纯函数，无副作用。
    /// </remarks>
    public static bool NeedsRefresh(DateTimeOffset? expiresAt, DateTimeOffset now)
        => expiresAt is null || expiresAt.Value - now <= TimeSpan.FromSeconds(60);
}
