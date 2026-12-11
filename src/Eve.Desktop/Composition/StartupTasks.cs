using Eve.Application.Schema;
using Eve.Application.Settings;
using Eve.Infrastructure.Data;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;

namespace Eve.Desktop.Composition;

/// <summary>容器建好后、页面构造前要跑的启动任务。</summary>
public sealed record StartupTasks(bool DatabaseReady, string UserDatabasePath, string DataRoot)
{
    /// <summary>执行启动任务。</summary>
    public int Run(IServiceProvider services)
    {
        ArgumentNullException.ThrowIfNull(services);

        // 0) 最早期：四库建表 / 老库补列（幂等）。
        services.GetRequiredService<ISchemaInitializer>().EnsureInitializedAsync().GetAwaiter().GetResult();

        var logger = services.GetRequiredService<ILoggerFactory>().CreateLogger("Eve.Startup");

        // 1) 单实例检测。只报告不阻止。
        var instanceLock = services.GetRequiredService<ISingleInstanceLock>();
        if (!instanceLock.TryAcquire())
        {
            logger.LogWarning(
                "检测到另一个 EveMerchant 实例正在运行（锁文件 {LockPath}）。"
                + "本次仍继续启动，但两个实例同时修改库存/计划时可能互相覆盖 —— 建议关掉其中一个。",
                instanceLock.LockPath);
        }

        // 2) 每日自动备份（受系统设置开关控制，后台静默执行不阻塞 UI 启动）。
        var autoBackup = services.GetService<IAppSettingsStore>()?.Load().AutoDailyBackup ?? true;
        if (autoBackup)
        {
            var backup = services.GetRequiredService<IUserDataBackup>();
            _ = Task.Run(() =>
            {
                try
                {
                    var result = backup.BackupIfNeededToday();
                    if (result is not null)
                    {
                        if (result.Path is null)
                        {
                            logger.LogWarning("自动备份失败：{Error}", result.Error);
                        }
                        else
                        {
                            logger.LogInformation("已备份用户数据 → {Path}（{Bytes} 字节）", result.Path, result.Bytes);
                        }
                    }
                }
                catch (IOException ex)
                {
                    logger.LogWarning(ex, "后台每日自动备份 IO 异常");
                }
                catch (UnauthorizedAccessException ex)
                {
                    logger.LogWarning(ex, "后台每日自动备份权限异常");
                }
            });
        }

        // 3) 补索引。
        return UserDbOptimizer.EnsureIndexes(UserDatabasePath);
    }
}
