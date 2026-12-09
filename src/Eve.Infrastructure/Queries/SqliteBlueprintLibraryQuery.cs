using Eve.Application.Queries;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>蓝图库查询的 SQLite 实现。**只读**。</summary>
/// <remarks>
/// 一条 SQL 跨三库：<c>user.user_blueprints</c>（持有）/ <c>ref.item</c>（蓝图名与产物名）
/// / <c>bp.blueprint_products</c>（产物与产出数）。
/// 材料成本、利润、利润率、状态四列依赖 P5 的聚合链路，本查询暂不填充（返回 null），
/// 界面按「—」显示 —— 不填假数据。
/// </remarks>
public sealed class SqliteBlueprintLibraryQuery : IBlueprintLibraryQuery
{
    private const string SelectSql =
        "SELECT ub.id, ub.blueprint_type_id, bp.zh_name, be.en_name, ub.is_bpo, " +
        "       ub.me_level, ub.te_level, ub.runs, ub.cost_per_run, h.name, " +
        "       pr.product_type_id, pi.zh_name, pi.en_name, ub.hangar_id, " +
        "       CASE WHEN EXISTS (SELECT 1 FROM bp.blueprint_activities ra " +
        "                          WHERE ra.blueprint_type_id = ub.blueprint_type_id " +
        "                            AND ra.activity = 'reaction') THEN 1 ELSE 0 END, " +
        "       COALESCE(CASE WHEN ub.blueprint_type_id IN (SELECT DISTINCT ip.product_type_id " +
        "              FROM bp.blueprint_products ip WHERE ip.activity = 'invention' " +
        "              AND NOT EXISTS (SELECT 1 FROM bp.blueprint_activities ia " +
        "                              WHERE ia.blueprint_type_id = ip.blueprint_type_id " +
        "                                AND ia.activity IN ('manufacturing', 'copying'))) " +
        "            THEN 3 " +
        "            WHEN ub.blueprint_type_id IN (SELECT DISTINCT product_type_id " +
        "              FROM bp.blueprint_products WHERE activity = 'invention') THEN 2 " +
        "            ELSE 1 END, 1) " +
        "FROM user.user_blueprints ub " +
        "LEFT JOIN user.hangars h ON h.id = ub.hangar_id " +
        "LEFT JOIN ref.item bp ON bp.type_id = ub.blueprint_type_id " +
        "LEFT JOIN ref.item be ON be.type_id = ub.blueprint_type_id " +
        "LEFT JOIN bp.blueprint_products pr ON pr.blueprint_type_id = ub.blueprint_type_id " +
        "     AND pr.activity = 'manufacturing' " +
        "LEFT JOIN ref.item pi ON pi.type_id = pr.product_type_id " +
        "ORDER BY h.name, bp.zh_name, ub.id";

    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteBlueprintLibraryQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyList<BlueprintRow> ListAll()
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User, DatabaseAlias.Ref, DatabaseAlias.Blueprint);
        using var command = scope.CreateCommand(SelectSql);
        using var reader = command.ExecuteReader();

        var rows = new List<BlueprintRow>();
        while (reader.Read())
        {
            rows.Add(new BlueprintRow(
                Id: reader.GetInt64(0),
                BlueprintTypeId: reader.GetInt32(1),
                Name: reader.IsDBNull(2) ? (reader.IsDBNull(3) ? null : reader.GetString(3)) : reader.GetString(2),
                IsBpo: !reader.IsDBNull(4) && reader.GetInt64(4) != 0,
                MeLevel: reader.IsDBNull(5) ? 0 : reader.GetInt32(5),
                TeLevel: reader.IsDBNull(6) ? 0 : reader.GetInt32(6),
                ProductTypeId: reader.IsDBNull(10) ? null : reader.GetInt32(10),
                ProductName: reader.IsDBNull(11) ? null : reader.GetString(11),
                CraftTimeSeconds: null,
                RunsLeft: reader.IsDBNull(7) ? 0 : reader.GetInt32(7),
                MaterialCost: null,
                Revenue: null,
                ProfitPerRun: null,
                MarginPercent: null,
                Status: null,
                BlueprintCost: reader.IsDBNull(8) ? null : reader.GetDouble(8),
                HangarName: reader.IsDBNull(9) ? null : reader.GetString(9),
                HangarId: reader.IsDBNull(12) ? 0 : reader.GetInt32(12),
                // Column order: 13 = ub.hangar_id, 14 = reaction flag, 15 = tech level.
                IsReaction: !reader.IsDBNull(14) && reader.GetInt32(14) == 1,
                TechLevel: reader.IsDBNull(15) ? 1 : reader.GetInt32(15)));
        }

        return rows;
    }

}
