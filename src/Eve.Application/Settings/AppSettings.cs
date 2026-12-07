namespace Eve.Application.Settings;

/// <summary>应用设置（少量、可读、可手改）。</summary>
/// <param name="EsiClientId">ESI 开发者应用的 client id。</param>
/// <remarks>
/// <para>
/// 只放**非机密**的配置。client id 会出现在用户浏览器的授权 URL 里，本来就不是秘密，
/// 放明文文件没问题；而 refresh token 那种必须走加密存储，不能放这里。
/// </para>
/// <para>
/// 单独一个文件而不是塞进 table-layouts.json：布局是随时被写的（拖列宽就写），
/// 混在一起会让「改个 client id」和「拖一下列宽」互相覆盖。
/// </para>
/// </remarks>
public sealed record AppSettings(string? EsiClientId)
{
    /// <summary>默认设置：未配置任何东西。</summary>
    /// <remarks>用显式类型标注：<c>new(null)</c> 在 record 上会与拷贝构造函数二义。</remarks>
    public static AppSettings Empty { get; } = new AppSettings(EsiClientId: null);
}

/// <summary>应用设置的读写口。</summary>
public interface IAppSettingsStore
{
    /// <summary>读取设置。</summary>
    /// <returns>设置；文件不存在或损坏时返回 <see cref="AppSettings.Empty"/>。</returns>
    /// <remarks>读取不应抛异常：配置坏了要能用默认值起来，否则程序打不开。</remarks>
    AppSettings Load();

    /// <summary>保存设置。</summary>
    /// <param name="settings">要保存的设置。</param>
    /// <remarks>副作用：写设置文件。</remarks>
    void Save(AppSettings settings);
}
