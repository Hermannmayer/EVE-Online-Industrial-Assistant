namespace Eve.Application.Security;

/// <summary>
/// 凭据保护。实现负责真正的加密，Domain 只定义落盘信封格式。
/// </summary>
/// <remarks>
/// 契约要点：**Protect 必须真的加密**。v1 在 DPAPI 不可用时降级成 base64 明文落盘，
/// 那是本次重构要消灭的隐患之一 —— v2 的实现如果做不到加密，必须抛出而不是降级。
/// </remarks>
public interface ISecretProtector
{
    /// <summary>当前平台是否有可用的加密后端。</summary>
    bool IsAvailable { get; }

    /// <summary>把明文加密成可落盘的字符串。</summary>
    /// <param name="plainText">明文；空串返回空串。</param>
    /// <returns><c>dpapi:</c> 前缀的密文。</returns>
    /// <exception cref="PlatformNotSupportedException">当前平台没有可用的加密后端。</exception>
    string Protect(string plainText);

    /// <summary>解密落盘字符串。</summary>
    /// <param name="stored">带前缀的落盘字符串。</param>
    /// <returns>明文；无法解密（格式不认识、密钥不匹配、数据损坏）时返回 null，不抛异常。</returns>
    /// <remarks>解密失败返回 null 而不是抛异常，是为了让 UI 能显示「需要重新授权」而不是崩溃。</remarks>
    string? TryUnprotect(string? stored);
}
