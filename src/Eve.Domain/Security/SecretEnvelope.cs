namespace Eve.Domain.Security;

/// <summary>
/// 凭据落盘格式的信封：用前缀标明「这段字符串是怎么保护起来的」。
/// 纯字符串处理，不涉及任何加密算法 —— 加解密在 Infrastructure 的实现里。
/// </summary>
/// <remarks>
/// <para>
/// 前缀存在的意义是让「读取方不必先知道它是什么格式」：v1 把 ESI 的
/// <c>refresh_token</c> / <c>access_token</c> 以**明文**写进 <c>esi_tokens</c> 表，
/// 只有 AI Key 走过 DPAPI。于是库里同时存在三种形态：
/// 明文、<c>b64:</c>（DPAPI 不可用时的降级）、<c>dpapi:</c>（真正的加密）。
/// </para>
/// <para>
/// 读取方靠前缀判断能不能直接用；没有已知前缀的一律视为**待迁移的明文**，
/// 由迁移流程加密后写回。这样既不会把明文误当密文解，也不会把密文误当明文用。
/// </para>
/// </remarks>
public static class SecretEnvelope
{
    /// <summary>DPAPI 加密后的前缀，与 v1 的 <c>services/ai_settings.py</c> 保持一致。</summary>
    public const string DpapiPrefix = "dpapi:";

    /// <summary>
    /// 无加密、仅 base64 的前缀。**只用于读旧数据**：v1 在 DPAPI 不可用时写这个。
    /// v2 不再产生它 —— 那等于明文落盘。
    /// </summary>
    public const string Base64Prefix = "b64:";

    /// <summary>判断一段落盘字符串是否已受保护（有已知前缀）。</summary>
    /// <param name="stored">从数据库读出的原始字符串。</param>
    /// <returns>已受保护返回 true；空串与无前缀明文返回 false。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static bool IsProtected(string? stored)
        => !string.IsNullOrEmpty(stored)
            && (stored.StartsWith(DpapiPrefix, StringComparison.Ordinal)
                || stored.StartsWith(Base64Prefix, StringComparison.Ordinal));

    /// <summary>判断一段落盘字符串是否是「需要加密后再落库」的明文。</summary>
    /// <param name="stored">从数据库读出的原始字符串。</param>
    /// <returns>非空且没有已知前缀时返回 true。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static bool NeedsMigration(string? stored)
        => !string.IsNullOrEmpty(stored) && !IsProtected(stored);

    /// <summary>判断是否是 v1 的「仅 base64」降级格式；这种数据等于是明文，必须重新用 DPAPI 加密。</summary>
    /// <param name="stored">从数据库读出的原始字符串。</param>
    /// <returns>是 b64 降级格式时返回 true。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static bool IsUnencryptedFallback(string? stored)
        => !string.IsNullOrEmpty(stored) && stored.StartsWith(Base64Prefix, StringComparison.Ordinal);

    /// <summary>剥掉前缀，取出载荷。</summary>
    /// <param name="stored">带前缀的落盘字符串。</param>
    /// <param name="prefix">被剥掉的前缀。</param>
    /// <returns>载荷部分；没有已知前缀时返回 null。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string? TryStrip(string? stored, out string prefix)
    {
        prefix = string.Empty;
        if (string.IsNullOrEmpty(stored))
        {
            return null;
        }

        if (stored.StartsWith(DpapiPrefix, StringComparison.Ordinal))
        {
            prefix = DpapiPrefix;
            return stored[DpapiPrefix.Length..];
        }

        if (stored.StartsWith(Base64Prefix, StringComparison.Ordinal))
        {
            prefix = Base64Prefix;
            return stored[Base64Prefix.Length..];
        }

        return null;
    }

    /// <summary>把加密结果包成可落盘的字符串。</summary>
    /// <param name="cipherText">加密后的字节。</param>
    /// <returns><c>dpapi:</c> 前缀加 base64。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string Wrap(ReadOnlySpan<byte> cipherText)
        => DpapiPrefix + Convert.ToBase64String(cipherText);
}
