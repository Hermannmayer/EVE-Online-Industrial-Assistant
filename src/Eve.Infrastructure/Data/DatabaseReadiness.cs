using Eve.Application.Schema;
using Microsoft.Data.Sqlite;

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

    /// <summary>检查六项核心数据内容门槛（对照 v1 init_check）。</summary>
    public static BootstrapReadiness InspectContent(EveDatabasePaths paths)
    {
        ArgumentNullException.ThrowIfNull(paths);

        var fileStatus = Inspect(paths);
        var (namedItems, missingRatio) = InspectItems(paths.Ref);
        var marketPrices = QueryCount(paths.Market, "SELECT COUNT(*) FROM market_prices");
        var blueprintActivities = QueryCount(paths.Blueprint, "SELECT COUNT(*) FROM blueprint_activities");
        var solarSystems = QueryCount(paths.Ref, "SELECT COUNT(*) FROM solar_system");
        var marketGroups = QueryCount(paths.Ref, "SELECT COUNT(*) FROM market_tree");

        return new BootstrapReadiness(
            NamedItemsCount: namedItems,
            MissingNameRatio: missingRatio,
            MarketPricesCount: marketPrices,
            BlueprintActivitiesCount: blueprintActivities,
            AllFilesPresent: fileStatus.AllPresent,
            MissingAliases: fileStatus.MissingAliases,
            SolarSystemsCount: solarSystems,
            MarketGroupsCount: marketGroups);
    }

    private static (int NamedCount, double MissingRatio) InspectItems(string refPath)
    {
        if (!File.Exists(refPath))
        {
            return (0, 1.0);
        }

        try
        {
            using var connection = OpenReadOnly(refPath);
            var total = ExecuteScalarInt(connection, "SELECT COUNT(*) FROM item");
            if (total < BootstrapReadiness.ItemsNamedReadyThreshold)
            {
                var named = ExecuteScalarInt(connection, "SELECT COUNT(*) FROM item WHERE en_name IS NOT NULL AND en_name != ''");
                return (named, 1.0);
            }

            var namedCount = ExecuteScalarInt(connection, "SELECT COUNT(*) FROM item WHERE en_name IS NOT NULL AND en_name != ''");
            var missingCount = ExecuteScalarInt(connection, "SELECT COUNT(*) FROM item WHERE en_name IS NULL OR en_name = ''");
            return (namedCount, (double)missingCount / Math.Max(total, 1));
        }
        catch (SqliteException)
        {
            return (0, 1.0);
        }
    }

    private static int QueryCount(string dbPath, string sql)
    {
        if (!File.Exists(dbPath))
        {
            return 0;
        }

        try
        {
            using var connection = OpenReadOnly(dbPath);
            return ExecuteScalarInt(connection, sql);
        }
        catch (SqliteException)
        {
            return 0;
        }
    }

    private static SqliteConnection OpenReadOnly(string path)
    {
        var connection = new SqliteConnection(new SqliteConnectionStringBuilder
        {
            DataSource = path,
            Mode = SqliteOpenMode.ReadOnly,
        }.ToString());
        connection.Open();
        return connection;
    }

    private static int ExecuteScalarInt(SqliteConnection connection, string sql)
    {
        using var command = connection.CreateCommand();
        command.CommandText = sql;
        var result = command.ExecuteScalar();
        return result is long l ? (int)l : result is int i ? i : 0;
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
