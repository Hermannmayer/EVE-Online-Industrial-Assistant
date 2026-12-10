using Eve.Application.Queries;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>Open market orders (SQLite).</summary>
public sealed class SqliteOpenOrderQuery : IOpenOrderQuery
{
    private readonly EveDatabase _database;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database gateway.</param>
    public SqliteOpenOrderQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyList<OpenOrderRow> ListAll()
    {
        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.User);
            using var command = scope.CreateCommand(
                "SELECT order_id, is_buy, price, volume_total, volume_remain, " +
                "       location_name, type_id, type_name, is_corp " +
                "FROM user.open_orders " +
                "ORDER BY price * volume_remain DESC");

            var rows = new List<OpenOrderRow>();
            using (var reader = command.ExecuteReader())
            {
                while (reader.Read())
                {
                    rows.Add(new OpenOrderRow(
                        OrderId: reader.GetInt64(0),
                        IsBuy: !reader.IsDBNull(1) && reader.GetInt64(1) != 0,
                        Price: reader.IsDBNull(2) ? 0 : reader.GetDouble(2),
                        VolumeTotal: reader.IsDBNull(3) ? 0 : reader.GetInt64(3),
                        VolumeRemain: reader.IsDBNull(4) ? 0 : reader.GetInt64(4),
                        LocationName: reader.IsDBNull(5) ? null : reader.GetString(5),
                        TypeId: reader.IsDBNull(6) ? 0 : reader.GetInt32(6),
                        TypeName: reader.IsDBNull(7) ? null : reader.GetString(7),
                        IsCorp: !reader.IsDBNull(8) && reader.GetInt64(8) != 0));
                }
            }

            return rows;
        }
        catch (SqliteException)
        {
            return [];
        }
    }
}