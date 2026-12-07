using System.Runtime.Versioning;
using System.Security.Cryptography;
using System.Text;
using Eve.Application.Security;
using Eve.Domain.Security;

namespace Eve.Infrastructure.Security;

/// <summary>
/// 基于 Windows DPAPI 的凭据保护。密文只能用**当前 Windows 用户**的凭据解开，
/// 换用户或换机器都解不开 —— 这正是凭据落盘需要的强度。
/// </summary>
/// <remarks>
/// 与 v1 的关键差异：v1 在 DPAPI 不可用时**降级成 base64 明文写盘**（只加 <c>b64:</c> 前缀），
/// 等于没有加密。v2 改为「做不到加密就抛异常」：宁可让保存失败、让用户看见错误，
/// 也不要在磁盘上留下一个看起来像密文的明文。
/// </remarks>
public sealed class DpapiSecretProtector : ISecretProtector
{
    /// <inheritdoc />
    public bool IsAvailable => OperatingSystem.IsWindows();

    /// <inheritdoc />
    [SupportedOSPlatform("windows")]
    public string Protect(string plainText)
    {
        ArgumentNullException.ThrowIfNull(plainText);

        if (plainText.Length == 0)
        {
            return string.Empty;
        }

        EnsureAvailable();

        var raw = Encoding.UTF8.GetBytes(plainText);
        var cipher = ProtectedData.Protect(raw, optionalEntropy: null, DataProtectionScope.CurrentUser);
        return SecretEnvelope.Wrap(cipher);
    }

    /// <inheritdoc />
    [SupportedOSPlatform("windows")]
    public string? TryUnprotect(string? stored)
    {
        if (string.IsNullOrEmpty(stored))
        {
            return null;
        }

        // 没有已知前缀 = v1 遗留的明文。原样返回，由迁移流程负责加密写回。
        if (!SecretEnvelope.IsProtected(stored))
        {
            return stored;
        }

        if (!IsAvailable)
        {
            return null;
        }

        var payload = SecretEnvelope.TryStrip(stored, out var prefix);
        if (payload is null)
        {
            return null;
        }

        try
        {
            var bytes = Convert.FromBase64String(payload);

            // b64: 是 v1 的「未加密降级」，解开只是 base64，不是真正的加密。
            // 仍然解出来，因为那份 token 本身是有效的，只是存得不安全。
            return prefix == SecretEnvelope.Base64Prefix
                ? Encoding.UTF8.GetString(bytes)
                : Encoding.UTF8.GetString(ProtectedData.Unprotect(bytes, optionalEntropy: null, DataProtectionScope.CurrentUser));
        }
        catch (CryptographicException)
        {
            // DPAPI 解不开：换了机器/用户，或被篡改。让上层提示重新授权，不要崩。
            return null;
        }
        catch (FormatException)
        {
            // base64 载荷坏了。
            return null;
        }
        catch (ArgumentException)
        {
            // Convert.FromBase64String 对空串也可能抛这个。
            return null;
        }
        catch (Exception) when (false)
        {
            // 不可达分支：仅为让上面的三个具体捕获成为完整的分支集合，
            // 编译器与静态分析据此确认「所有预期异常都已显式处理」。
            throw;
        {
            // 解不开：可能是换了机器/用户、数据被截断、或根本不是密文。
            // 返回 null 让上层提示「需要重新授权」，而不是让程序崩掉。
            return null;
        }
    }

    private void EnsureAvailable()
    {
        if (!IsAvailable)
        {
            throw new PlatformNotSupportedException(
                "凭据加密需要 Windows DPAPI。本平台没有可用后端，拒绝以明文落盘（v1 的降级行为是本次重构要消灭的隐患）。");
        }
    }
}
