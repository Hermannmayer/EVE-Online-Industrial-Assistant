using Eve.Application.Queries;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>库存查询的 SQLite 实现。**只读**。</summary>
/// <remarks>
/// 需要同时读 user 库（库存与机库）与 ref 库（物品名），
/// 这正是「四库 ATTACH」设计的好处：一条 SQL 跨库 JOIN，不用两次查询再在内存里拼。
/// </remarks>
public sealed class SqliteInventoryQuery : IInventoryQuery
{
    private const string SelectSql =
        "SELECT h.id, h.name, i.type_id, it.zh_name, i.quantity, i.cost_price " +
        "FROM user.inventory_items i " +
        "JOIN user.hangars h ON h.id = i.hangar_id " +
        "LEFT JOIN ref.item it ON it.type_id = i.type_id " +
        "ORDER BY h.name, it.zh_name, i.type_id";

    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteInventoryQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyList<InventoryRow> ListAll()
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User, DatabaseAlias.Ref);
        using var command = scope.CreateCommand(SelectSql);
        using var reader = command.ExecuteReader();

        var rows = new List<InventoryRow>();
        while (reader.Read())
        {
            rows.Add(new InventoryRow(
                reader.GetInt64(0),
                reader.IsDBNull(1) ? null : reader.GetString(1),
                reader.GetInt32(2),
                reader.IsDBNull(3) ? null : reader.GetString(3),
                reader.IsDBNull(4) ? 0 : reader.GetInt64(4),
                reader.IsDBNull(5) ? null : reader.GetDouble(5)));
        }

        return rows;
    }
}
