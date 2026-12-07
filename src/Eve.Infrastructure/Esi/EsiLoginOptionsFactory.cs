using Eve.Application.Esi;
using Eve.Application.Settings;

namespace Eve.Infrastructure.Esi;

/// <summary>按当前设置造授权配置。</summary>
/// <remarks>
/// 每次调用都重读设置：用户在设置页改了 client id，下一次授权立刻用新的，
/// 不必重启程序。
/// </remarks>
public sealed class EsiLoginOptionsFactory : IEsiLoginOptionsFactory
{
    /// <summary>默认回调端口（与 v1 一致）。</summary>
    public const int DefaultCallbackPort = 8721;

    private readonly IAppSettingsStore _settings;

    /// <summary>创建工厂。</summary>
    /// <param name="settings">设置读写。</param>
    public EsiLoginOptionsFactory(IAppSettingsStore settings)
    {
        ArgumentNullException.ThrowIfNull(settings);
        _settings = settings;
    }

    /// <inheritdoc />
    public TimeSpan Timeout => TimeSpan.FromMinutes(10);

    /// <inheritdoc />
    public EsiLoginOptions Create()
    {
        var clientId = _settings.Load().EsiClientId ?? string.Empty;

        return new EsiLoginOptions(
            clientId,
            DefaultCallbackPort,
            EsiLoginOptions.DefaultScopes)
        {
            Timeout = Timeout,
        };
    }
}
