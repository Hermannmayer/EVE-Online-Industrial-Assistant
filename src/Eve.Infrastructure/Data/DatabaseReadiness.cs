namespace Eve.Infrastructure.Data;

/// <summary>四个库的存在性与 schema 版本快照，用于启动自检与诊断输出。</summary>
/// <param name="Ref">参考库状态。</param>
/// <param name="Market">市场库状态。</param>
/// <param name="User">用户库状态。</param>
/// <param name="Blueprint">蓝图库状态。</param>
public sealed record DatabaseReadiness(
    DatabaseFileStatus Ref,
    DatabaseFileStatus Market,
    DatabaseFileStatus User,
    DatabaseFileStatus Blueprint)
{
    /// <summary>四个库是否都存在。缺任何一个都意味着需要先导入或迁移数据。</summary>
    public bool AllPresent => Ref.Exists && Market.Exists && User.Exists && Blueprint.Exists;

    /// <summary>缺失的库别名（用于日志与提示文案）。</summary>
    public IReadOnlyList<string> MissingAliases
    {
        get
        {
            var missing = new List<string>();
            if (!Ref.Exists) { missing.Add("ref"); }
            if (!Market.Exists) { missing.Add("mkt"); }
            if (!User.Exists) { missing.Add("user"); }
            if (!Blueprint.Exists) { missing.Add("bp"); }
            return missing;
        }
    }

    /// <summary>逐库检查给定路径集合下的文件状态。</summary>
    /// <param name="paths">四个库的路径。</param>
    /// <returns>状态快照。</returns>
    /// <remarks>副作用：读取文件系统元数据（不打开数据库）。</remarks>
    public static DatabaseReadiness Inspect(EveDatabasePaths paths)
    {
        ArgumentNullException.ThrowIfNull(paths);

        return new DatabaseReadiness(
            DatabaseFileStatus.Inspect(paths.Ref),
            DatabaseFileStatus.Inspect(paths.Market),
            DatabaseFileStatus.Inspect(paths.User),
            DatabaseFileStatus.Inspect(paths.Blueprint));
    }
}

/// <summary>单个数据库文件的状态。</summary>
/// <param name="Path">文件路径。</param>
/// <param name="Exists">是否存在。</param>
/// <param name="SizeBytes">文件字节数；不存在时为 0。</param>
public readonly record struct DatabaseFileStatus(string Path, bool Exists, long SizeBytes)
{
    /// <summary>检查一个数据库文件。</summary>
    /// <param name="path">文件路径。</param>
    /// <returns>状态。</returns>
    /// <remarks>副作用：读取文件系统元数据。</remarks>
    public static DatabaseFileStatus Inspect(string path)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(path);

        var info = new FileInfo(path);
        return info.Exists
            ? new DatabaseFileStatus(path, true, info.Length)
            : new DatabaseFileStatus(path, false, 0);
    }
}
