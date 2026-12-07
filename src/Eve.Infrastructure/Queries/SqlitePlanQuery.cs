using Eve.Application.Queries;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>生产计划查询的 SQLite 实现。**只读**。</summary>
public sealed class SqlitePlanQuery : IPlanQuery
{
    private const string SelectSql =
        "SELECT id, product_type_id, product_name, blueprint_type_id, runs, parallels, " +
        " me_level, te_level, facility, char_name, status, profit, market_margin, " +
        " personal_margin, material_cost, iskph, daily_output, calculated_time, " +
        " group_number, sub_level, materials_ready, notes, activity, created_at " +
        "FROM user.production_plans ORDER BY created_at DESC, id ASC";

    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqlitePlanQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyList<PlanListRow> ListAll()
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User);
        using var command = scope.CreateCommand(SelectSql);
        using var reader = command.ExecuteReader();

        var rows = new List<PlanListRow>();
        while (reader.Read())
        {
            rows.Add(new PlanListRow(
                reader.GetInt64(0),
                reader.GetInt32(1),
                reader.IsDBNull(2) ? null : reader.GetString(2),
                reader.IsDBNull(3) ? null : reader.GetInt32(3),
                reader.IsDBNull(4) ? 1 : reader.GetInt32(4),
                reader.IsDBNull(5) ? 1 : reader.GetInt32(5),
                reader.IsDBNull(6) ? 0 : reader.GetInt32(6),
                reader.IsDBNull(7) ? 0 : reader.GetInt32(7),
                reader.IsDBNull(8) ? null : reader.GetString(8),
                reader.IsDBNull(9) ? null : reader.GetString(9),
                reader.IsDBNull(10) ? null : reader.GetString(10),
                reader.IsDBNull(11) ? 0 : reader.GetDouble(11),
                reader.IsDBNull(12) ? 0 : reader.GetDouble(12),
                reader.IsDBNull(13) ? 0 : reader.GetDouble(13),
                reader.IsDBNull(14) ? 0 : reader.GetDouble(14),
                reader.IsDBNull(15) ? 0 : reader.GetDouble(15),
                reader.IsDBNull(16) ? 0 : reader.GetDouble(16),
                reader.IsDBNull(17) ? 0 : reader.GetDouble(17),
                reader.IsDBNull(18) ? 0 : reader.GetInt32(18),
                reader.IsDBNull(19) ? 0 : reader.GetInt32(19),
                !reader.IsDBNull(20) && reader.GetInt64(20) != 0,
                reader.IsDBNull(21) ? null : reader.GetString(21),
                reader.IsDBNull(22) ? null : reader.GetString(22),
                reader.IsDBNull(23) ? null : reader.GetString(23)));
        }

        return rows;
    }
}
