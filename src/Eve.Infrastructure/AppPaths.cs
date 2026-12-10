namespace Eve.Infrastructure;

/// <summary>
/// 数据目录解析。旧版是「目录放 exe 旁」，新版两种模式都支持：
/// 便携模式（exe 旁存在 portable.flag）与 LocalAppData。数据目录的终选待 ADR（架构文档 §15 第 5 项）。
/// </summary>
public sealed class AppPaths
{
    public const string DataDirectoryEnvironmentVariable = "EVE_DATA_DIR";

    private AppPaths(string dataRoot) => DataRoot = dataRoot;

    public string DataRoot { get; }

    public string LogsDirectory => Path.Combine(DataRoot, "logs");

    public string CrashDirectory => Path.Combine(DataRoot, "crashes");

    public string DatabaseDirectory => Path.Combine(DataRoot, "database");

    /// <summary>Type icon cache, one PNG per type id.</summary>
    /// <remarks>
    /// Mirrors v1's <c>data/caches/icons/{type_id}.png</c> layout, so a user migrating
    /// from v1 can copy the folder across instead of re-downloading every icon.
    /// </remarks>
    public string IconsDirectory => Path.Combine(DataRoot, "caches", "icons");

    public string SettingsFile => Path.Combine(DataRoot, "settings.json");

    public static AppPaths Resolve(string? explicitRoot = null)
    {
        if (!string.IsNullOrWhiteSpace(explicitRoot))
        {
            return new AppPaths(Path.GetFullPath(explicitRoot));
        }

        var fromEnvironment = Environment.GetEnvironmentVariable(DataDirectoryEnvironmentVariable);
        if (!string.IsNullOrWhiteSpace(fromEnvironment))
        {
            return new AppPaths(Path.GetFullPath(fromEnvironment));
        }

        if (File.Exists(Path.Combine(AppContext.BaseDirectory, "portable.flag")))
        {
            return new AppPaths(AppContext.BaseDirectory);
        }

        var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        return new AppPaths(Path.Combine(localAppData, "EveMerchant"));
    }

    /// <summary>创建所有子目录；启动时调用一次，失败即抛出，不静默降级。</summary>
    public void EnsureCreated()
    {
        Directory.CreateDirectory(DataRoot);
        Directory.CreateDirectory(LogsDirectory);
        Directory.CreateDirectory(CrashDirectory);
        Directory.CreateDirectory(DatabaseDirectory);
    }
}
