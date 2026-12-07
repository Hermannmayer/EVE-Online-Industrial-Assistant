using Eve.Application.Commands;
using Eve.Application.Queries;
using Eve.Application.Settings;
using Eve.Desktop.Views;
using Eve.Infrastructure;
using Eve.Infrastructure.Data;
using Eve.Infrastructure.Logging;
using Eve.Infrastructure.Commands;
using Eve.Infrastructure.Queries;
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
        services.AddSingleton<IInventoryQuery, SqliteInventoryQuery>();
        services.AddSingleton<IPlannedUsageQuery, SqlitePlannedUsageQuery>();
        services.AddSingleton<IMarketValuationQuery, SqliteMarketValuationQuery>();
        services.AddSingleton<IBlueprintLibraryQuery, SqliteBlueprintLibraryQuery>();
        services.AddSingleton<IBlueprintEconomicsQuery, SqliteBlueprintEconomicsQuery>();
        services.AddSingleton<IClock, SystemClock>();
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
                readiness.AllPresent ? sp.GetRequiredService<IPlannedUsageQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IMarketValuationQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IBlueprintLibraryQuery>() : null,
                readiness.AllPresent ? sp.GetRequiredService<IBlueprintEconomicsQuery>() : null),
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
