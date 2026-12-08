using Eve.Application.Queries;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>资产快照的 SQLite 查询。</summary>
/// <remarks>只读 user 库。快照由 v1 时代的历史数据与后续采集共同产生，这里只负责读。</remarks>
public sealed class SqliteAssetSnapshotQuery : IAssetSnapshotQuery
{
    private const string Sql =
        "SELECT snap_date, COALESCE(total, 0), COALESCE(orders, 0), COALESCE(inventory, 0), " +
        "       COALESCE(line_value, 0), COALESCE(wallet, 0) " +
        "FROM user.asset_snapshots ORDER BY snap_date DESC LIMIT $limit";

    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteAssetSnapshotQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyList<AssetSnapshotRow> ListRecent(int days = 90)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User);
        using var command = scope.CreateCommand(Sql);
        command.Parameters.AddWithValue("$limit", Math.Max(1, days));

        var rows = new List<AssetSnapshotRow>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            rows.Add(new AssetSnapshotRow(
                reader.GetString(0),
                reader.GetDouble(1),
                reader.GetDouble(2),
                reader.GetDouble(3),
                reader.GetDouble(4),
                reader.GetDouble(5)));
        }

        return rows;
    }
}
