using Eve.Application.Assets;
using Eve.Application.Commands;
using Eve.Application.Esi;
using Eve.Application.Queries;
using Eve.Application.Sde;
using Eve.Application.Security;
using Eve.Domain.Sde;
using Eve.Application.Settings;
using Eve.Desktop.Views;
using Eve.Infrastructure;
using Eve.Infrastructure.Data;
using Eve.Infrastructure.Logging;
using Eve.Infrastructure.Assets;
using Eve.Infrastructure.Commands;
using Eve.Infrastructure.Esi;
using Eve.Infrastructure.Queries;
using Eve.Infrastructure.Sde;
using Eve.Infrastructure.Security;
using Eve.Infrastructure.Settings;
using Eve.Kernel;
using Eve.Presentation.Shell;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;

namespace Eve.Desktop.Composition;

/// <summary>
/// 组合根：构造函数注入，不用服务定位器（架构文档 §4.5）。
/// 只有 Desktop 引用全部项目，其余层按 §3 的方向单向依赖。
/// </summary>
internal sealed class AppServices : IDisposable
{
    private readonly ServiceProvider _provider;

    private AppServices(ServiceProvider provider, AppPaths paths, ILogger logger)
    {
        _provider = provider;
        Paths = paths;
        Logger = logger;
    }

    public AppPaths Paths { get; }

    public ILogger Logger { get; }

    /// <summary>读出已授权角色 id；任何失败都返回空集合。</summary>
    /// <remarks>
    /// 放在容器构建之后调用，避免为了读一次令牌又建一个 <c>ServiceProvider</c>
    /// （那会造出第二套单例，包括第二个 EveDatabase）。
    /// </remarks>
    private static IReadOnlyList<int> LoadAuthorizedCharacters(
        IServiceProvider provider,
        DatabaseReadiness readiness,
        ILogger? logger)
    {
        if (!readiness.AllPresent)
        {
            return [];
        }

        try
        {
            var store = provider.GetService<IEsiTokenStore>();
            if (store is null)
            {
                return [];
            }

            var ids = store.ListAsync().GetAwaiter().GetResult()
                .Select(t => t.CharacterId)
                .ToArray();
            logger?.LogInformation("ESI 已授权角色 {Count} 个", ids.Length);
            return ids;
        }
        catch (InvalidOperationException ex)
        {
            logger?.LogWarning(ex, "读取 ESI 令牌失败，资产同步不可用");
            return [];
        }
        catch (Eve.Application.Esi.EsiAuthException ex)
        {
            logger?.LogWarning(ex, "解密 ESI 令牌失败，资产同步不可用");
            return [];
        }
    }

    public static AppServices Create(string? initialPageKey = null)
    {
        var paths = AppPaths.Resolve();
        paths.EnsureCreated();

        var databasePaths = new EveDatabasePaths(
            Ref: Path.Combine(paths.DatabaseDirectory, "reference.db"),
            Market: Path.Combine(paths.DatabaseDirectory, "market.db"),
            User: Path.Combine(paths.DatabaseDirectory, "user.db"),
            Blueprint: Path.Combine(paths.DatabaseDirectory, "blueprint.db"));

        var services = new ServiceCollection();
        services.AddSingleton(paths);
        services.AddSingleton(databasePaths);
        services.AddSingleton(sp => new EveDatabase(sp.GetRequiredService<EveDatabasePaths>()));
        services.AddSingleton<IItemQuery, SqliteItemQuery>();
        services.AddSingleton<IMarketPriceQuery, SqliteMarketPriceQuery>();
        services.AddSingleton<IBlueprintQuery, SqliteBlueprintQuery>();
        services.AddSingleton<IPlanQuery, SqlitePlanQuery>();
        services.AddSingleton<IPlanRepository, SqlitePlanRepository>();
        services.AddSingleton<ITableLayoutStore, JsonTableLayoutStore>();
        services.AddSingleton<IAppSettingsStore, JsonAppSettingsStore>();
        services.AddSingleton<IInventoryQuery, SqliteInventoryQuery>();
        services.AddSingleton<IPlannedUsageQuery, SqlitePlannedUsageQuery>();
        services.AddSingleton<IMarketValuationQuery, SqliteMarketValuationQuery>();
        services.AddSingleton<IBlueprintLibraryQuery, SqliteBlueprintLibraryQuery>();
        services.AddSingleton<IBlueprintEconomicsQuery, SqliteBlueprintEconomicsQuery>();
        services.AddSingleton<INameAppraisalQuery, SqliteNameAppraisalQuery>();
        services.AddSingleton<IAssetSnapshotQuery, SqliteAssetSnapshotQuery>();
        services.AddSingleton<IArbitrageQuery, SqliteArbitrageQuery>();
        services.AddSingleton<IClock, SystemClock>();

        // ── ESI 全套 ──
        // 公共客户端只需 client id（PKCE 替代 secret）。没配置时下游会给出
        // 「需要先授权」的提示，而不是发一个注定失败的请求。
        services.AddSingleton(_ => new EsiClientCredentials(
            Environment.GetEnvironmentVariable("EVE_ESI_CLIENT_ID") ?? string.Empty));
        services.AddSingleton<IEsiOAuth>(sp => new EsiOAuthClient(
            sp.GetRequiredService<HttpClient>(),
            new EsiOAuthOptions(sp.GetRequiredService<EsiClientCredentials>().ClientId)));
        services.AddSingleton<IEsiApi>(sp => new EsiApiClient(sp.GetRequiredService<HttpClient>()));
        // SqliteEsiTokenStore 依赖 ISecretProtector —— 漏注册的话 ValidateOnBuild
        // 会在启动时直接抛，整个程序打不开（不是「功能不可用」而是「起不来」）。
        services.AddSingleton<ISecretProtector, DpapiSecretProtector>();
        services.AddSingleton<IEsiTokenStore, SqliteEsiTokenStore>();
        services.AddSingleton<IEsiSessionDependencies, EsiSessionTokenAdapter>();
        services.AddSingleton<IEsiSession, EsiSession>();
        services.AddSingleton<IAssetSyncService, AssetSyncService>();
        services.AddSingleton<ICorpAssetSyncService, CorpAssetSyncService>();
        services.AddSingleton<IEsiLoginOptionsFactory, EsiLoginOptionsFactory>();

        // ── SDE 静态数据 ──
        // 112 MB 的下载 + 解压，超时必须给足；默认 100 秒会在慢网络上必然失败。
        services.AddSingleton(_ => new HttpClient { Timeout = TimeSpan.FromMinutes(10) });
        services.AddSingleton<ISdeDownloader>(sp => new SdeDownloader(
            sp.GetRequiredService<HttpClient>(),
            Path.Combine(paths.DatabaseDirectory, "sde")));
        services.AddSingleton<ISdeImportService, SdeImportService>();
        // EsiLoginFlow 需要每次按当前设置造 options，所以用工厂解析而不是注入固定实例。
        services.AddSingleton<IEsiLoginFlow>(sp => new EsiLoginFlow(
            sp.GetRequiredService<IEsiLoginOptionsFactory>().Create(),
            sp.GetRequiredService<IEsiOAuth>()));
        services.AddLogging(builder =>
        {
            builder.SetMinimumLevel(LogLevel.Debug);
            builder.AddProvider(new FileLoggerProvider(paths));
        });
        var environmentLines = EnvironmentReport.Build(paths);

        // 数据库缺失时页面仍然要能起来：这里按「四库是否齐」决定传实例还是 null，
        // 由页面把原因显示出来，而不是让整个程序打不开。
        // 实例从容器取，不要手动 new —— 手动 new 会造出第二个 EveDatabase（第二条连接缓存）。
        var readiness = DatabaseReadiness.Inspect(databasePaths);

        services.AddSingleton(sp => new MainWindowViewModel(
            Navigation.Build(
                environmentLines,
                readiness.AllPresent ? sp.GetRequiredService<IItemQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IPlanQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IPlanRepository>() : null,
                readiness.AllPresent ? sp.GetRequiredService<ITableLayoutStore>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IInventoryQuery>() : null,
                // 角色来自令牌仓储（解密后的）。读失败就当空 —— 库存页仍能显示手工数据。
                LoadAuthorizedCharacters(sp, readiness, sp.GetService<ILogger<MainWindow>>()),
                readiness.AllPresent ? sp.GetRequiredService<IPlannedUsageQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IMarketValuationQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IBlueprintLibraryQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IBlueprintEconomicsQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IAssetSyncService>() : null,
                sp.GetService<IAppSettingsStore>(),
                sp.GetService<IEsiLoginFlow>(),
                readiness.AllPresent ? sp.GetRequiredService<IEsiTokenStore>() : null,
                sp.GetService<IEsiLoginOptionsFactory>(),
                sp.GetService<ISdeImportService>(),
                readiness.AllPresent ? sp.GetRequiredService<INameAppraisalQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IAssetSnapshotQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IArbitrageQuery>() : null),
            initialPageKey));
        services.AddSingleton(sp => new MainWindow { DataContext = sp.GetRequiredService<MainWindowViewModel>() });

        var provider = services.BuildServiceProvider(new ServiceProviderOptions
        {
            ValidateOnBuild = true,
            ValidateScopes = true,
        });

        var logger = provider.GetRequiredService<ILoggerFactory>().CreateLogger("Eve.Startup");
        logger.LogInformation("启动 EveMerchant，数据目录 {DataRoot}", paths.DataRoot);

        // 启动自检：数据库缺失不是致命错误（首次运行或还没导入数据），但必须在日志里
        // 留下明确线索，否则界面空着会让人以为程序坏了。
        if (readiness.AllPresent)
        {
            logger.LogInformation(
                "四个数据库就绪：ref={RefSize} mkt={MarketSize} user={UserSize} bp={BlueprintSize} 字节",
                readiness.Ref.SizeBytes,
                readiness.Market.SizeBytes,
                readiness.User.SizeBytes,
                readiness.Blueprint.SizeBytes);
        }
        else
        {
            logger.LogWarning(
                "数据库缺失：{Missing}（目录 {DatabaseDirectory}）。界面可启动，但依赖数据的页面会为空。",
                string.Join(", ", readiness.MissingAliases),
                paths.DatabaseDirectory);
        }

        return new AppServices(provider, paths, logger);
    }

    public MainWindow CreateMainWindow() => _provider.GetRequiredService<MainWindow>();

    public void Dispose()
    {
        Logger.LogInformation("退出 EveMerchant");
        _provider.Dispose();
    }
}
