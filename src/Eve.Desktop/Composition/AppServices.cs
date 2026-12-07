using Eve.Desktop.Views;
using Eve.Infrastructure;
using Eve.Infrastructure.Logging;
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

        var services = new ServiceCollection();
        services.AddSingleton(paths);
        services.AddSingleton<IClock, SystemClock>();
        services.AddLogging(builder =>
        {
            builder.SetMinimumLevel(LogLevel.Debug);
            builder.AddProvider(new FileLoggerProvider(paths));
        });
        var environmentLines = EnvironmentReport.Build(paths);
        services.AddSingleton(_ => new MainWindowViewModel(Navigation.Build(environmentLines), initialPageKey));
        services.AddSingleton(sp => new MainWindow { DataContext = sp.GetRequiredService<MainWindowViewModel>() });

        var provider = services.BuildServiceProvider(new ServiceProviderOptions
        {
            ValidateOnBuild = true,
            ValidateScopes = true,
        });

        var logger = provider.GetRequiredService<ILoggerFactory>().CreateLogger("Eve.Startup");
        logger.LogInformation("启动 EveMerchant，数据目录 {DataRoot}", paths.DataRoot);
        return new AppServices(provider, paths, logger);
    }

    public MainWindow CreateMainWindow() => _provider.GetRequiredService<MainWindow>();

    public void Dispose()
    {
        Logger.LogInformation("退出 EveMerchant");
        _provider.Dispose();
    }
}
