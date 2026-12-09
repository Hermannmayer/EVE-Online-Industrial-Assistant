using Eve.Application.Queries;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>生产计划查询的 SQLite 实现。**只读**。</summary>
public sealed class SqlitePlanQuery : IPlanQuery
{
    private const string SelectSql =
        "SELECT p.id, p.product_type_id, p.product_name, p.blueprint_type_id, p.runs, p.parallels, " +
        " p.me_level, p.te_level, p.facility, p.char_name, p.status, p.profit, p.market_margin, " +
        " p.personal_margin, p.material_cost, p.iskph, p.daily_output, p.calculated_time, " +
        " p.group_number, p.sub_level, p.materials_ready, p.notes, p.activity, p.created_at, " +
        " COALESCE(bp.quantity, 1), p.component_parent_type_id, p.started_at " +
        "FROM user.production_plans p " +
        // 单轮产出：多用于「自制成本/件」的分母。不带这一列的话那列只能拿
        // 「材料总额 ÷ 作业数」近似 —— 而 4805 个制造配方里有 362 个 quantity > 1
        // （最大 5000，弹药类），那种计划会高估 5000 倍。
        // production_plans.product_type_id means different things per activity: a
        // manufacturing plan stores the product id, an invention plan stores the
        // **blueprint** id (26389, whose product is 26388). Joining only on the
        // product side silently gave every invention plan the default yield of 1.
        "LEFT JOIN bp.blueprint_products bp " +
        "  ON (bp.product_type_id = p.product_type_id " +
        "      OR bp.blueprint_type_id = p.product_type_id) " +
        " AND bp.activity = 'manufacturing' " +
        "ORDER BY p.created_at DESC, p.id ASC";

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
        // 需要 bp 库：单轮产出在 blueprint_products 里。
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User, DatabaseAlias.Blueprint);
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
                reader.IsDBNull(23) ? null : reader.GetString(23),
                reader.IsDBNull(24) ? 1 : reader.GetInt32(24),
                reader.IsDBNull(25) ? null : reader.GetInt32(25),
                reader.IsDBNull(26) ? null : reader.GetString(26)));
        }

        return rows;
    }
}
