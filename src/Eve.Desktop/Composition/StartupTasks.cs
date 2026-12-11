using Eve.Application.Schema;
using Eve.Infrastructure.Data;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;

namespace Eve.Desktop.Composition;

/// <summary>容器建好后、页面构造前要跑的启动任务。</summary>
/// <param name="DatabaseReady">四库是否齐全。</param>
/// <param name="UserDatabasePath">user.db 的文件路径。</param>
/// <param name="DataRoot">数据根目录（锁文件放这里）。</param>
/// <remarks>
/// 抽成独立类型是为了**拿到已建好的容器**再去跑：
/// 如果在注册阶段就 BuildServiceProvider() 去取 EveDatabase，
/// 会造出第二个容器与第二条连接缓存 —— 那正是组合根注释里警告的做法。
/// </remarks>
public sealed record StartupTasks(bool DatabaseReady, string UserDatabasePath, string DataRoot)
{
    /// <summary>执行启动任务。</summary>
    /// <param name="services">已建好的容器。</param>
    /// <returns>实际建立成功的索引数。</returns>
    /// <remarks>副作用：写 user 库结构、可能写备份文件。</remarks>
    public int Run(IServiceProvider services)
    {
        ArgumentNullException.ThrowIfNull(services);

        // 0) 最早期：空库建表 / 老库补列（幂等）。必须在 DatabaseReady 判断之前，否则空库永远建不起来。
        services.GetRequiredService<ISchemaInitializer>().EnsureInitializedAsync().GetAwaiter().GetResult();

        if (!DatabaseReady)
        {
            return 0;
        }

        // 1) 每天最多一次的自动备份。放在索引之前：备份记录的是「任何改动之前」的状态。
        //    失败不阻断启动（磁盘满不该让人打不开程序），但要留痕。
        var logger = services.GetRequiredService<ILoggerFactory>().CreateLogger("Eve.Startup");

        // 0) 单实例检测。**只报告不阻止**：用户可能只是想再开一个窗口看别的东西，
        //    强行退出是越权。但多开确实会让 user.db 出现丢失更新，所以必须留痕。
        var instanceLock = services.GetRequiredService<ISingleInstanceLock>();
        if (!instanceLock.TryAcquire())
        {
            logger.LogWarning(
                "检测到另一个 EveMerchant 实例正在运行（锁文件 {LockPath}）。"
                + "本次仍继续启动，但两个实例同时修改库存/计划时可能互相覆盖 —— 建议关掉其中一个。",
                instanceLock.LockPath);
        }

        var backup = services.GetRequiredService<IUserDataBackup>();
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

        // 2) 补索引。
        return UserDbOptimizer.EnsureIndexes(UserDatabasePath);
    }
}
