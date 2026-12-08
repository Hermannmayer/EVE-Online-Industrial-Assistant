using Eve.Infrastructure.Data;
using Microsoft.Extensions.DependencyInjection;

namespace Eve.Desktop.Composition;

/// <summary>容器建好后、页面构造前要跑的启动任务。</summary>
/// <param name="DatabaseReady">四库是否齐全。</param>
/// <param name="UserDatabasePath">user.db 的文件路径。</param>
/// <remarks>
/// 抽成独立类型是为了**拿到已建好的容器**再去跑：
/// 如果在注册阶段就 BuildServiceProvider() 去取 EveDatabase，
/// 会造出第二个容器与第二条连接缓存 —— 那正是组合根注释里警告的做法。
/// </remarks>
public sealed record StartupTasks(bool DatabaseReady, string UserDatabasePath)
{
    /// <summary>执行启动任务。</summary>
    /// <returns>实际建立成功的索引数。</returns>
    /// <remarks>副作用：写 user 库的结构。失败不抛异常（只影响首次查询速度）。</remarks>
    public int Run()
    {
        if (!DatabaseReady)
        {
            return 0;
        }

        return UserDbOptimizer.EnsureIndexes(UserDatabasePath);
    }
}
