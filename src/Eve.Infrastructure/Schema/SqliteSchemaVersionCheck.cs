using Eve.Application.Schema;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Schema;

/// <summary>读 <c>PRAGMA user_version</c> 判断四个库的 schema 版本。</summary>
/// <remarks>
/// <para>
/// 版本号照 v1 的 DB_SCHEMA_VERSIONS：ref=1 / mkt=4 / user=24 / bp=3。
/// </para>
/// <para>
/// **只读**：不迁移、不写库。先让「版本不对」可见，
/// 迁移链路要等备份做好、按版本逐级升，那是另一件事。
/// </para>
/// </remarks>
public sealed class SqliteSchemaVersionCheck : ISchemaVersionCheck
{
    private readonly EveDatabasePaths _paths;

    /// <summary>创建检查器。</summary>
    /// <param name="paths">四个库的路径。</param>
    public SqliteSchemaVersionCheck(EveDatabasePaths paths)
    {
        ArgumentNullException.ThrowIfNull(paths);
        _paths = paths;
    }

    /// <inheritdoc />
    public IReadOnlyDictionary<string, int> Expected { get; } =
        new Dictionary<string, int>(StringComparer.Ordinal)
        {
            ["ref"] = 1,
            ["mkt"] = 4,
            ["user"] = 24,
            ["bp"] = 3,
        };

    /// <inheritdoc />
    public IReadOnlyList<SchemaVersionStatus> Check()
    {
        var pairs = new (string Alias, string Path)[]
        {
            ("ref", _paths.Ref),
            ("mkt", _paths.Market),
            ("user", _paths.User),
            ("bp", _paths.Blueprint),
        };

        var results = new List<SchemaVersionStatus>(pairs.Length);

        foreach (var (alias, path) in pairs)
        {
            if (!File.Exists(path))
            {
                continue;
            }

            var expected = Expected.TryGetValue(alias, out var want) ? want : 0;
            var actual = ReadUserVersion(path);

            var state = actual switch
            {
                < 0 => SchemaState.Unreadable,
                _ when actual == expected => SchemaState.Match,
                _ when actual < expected => SchemaState.Older,
                _ => SchemaState.Newer,
            };

            results.Add(new SchemaVersionStatus(alias, path, actual, expected, state));
        }

        return results;
    }

    /// <summary>读 user_version；读不出来返回 -1。</summary>
    /// <remarks>
    /// 用只读连接：这一眼检查绝不该改动用户的库。
    /// 文件被别的进程锁住时返回 -1（判为 Unreadable），而不是抛异常打断启动。
    /// </remarks>
    private static int ReadUserVersion(string path)
    {
        try
        {
            using var connection = new SqliteConnection(new SqliteConnectionStringBuilder
            {
                DataSource = path,
                Mode = SqliteOpenMode.ReadOnly,
            }.ToString());

            connection.Open();

            using var command = connection.CreateCommand();
            command.CommandText = "PRAGMA user_version";

            var value = command.ExecuteScalar();
            return value is long v ? (int)v : -1;
        }
        catch (SqliteException)
        {
            return -1;
        }
    }
}
