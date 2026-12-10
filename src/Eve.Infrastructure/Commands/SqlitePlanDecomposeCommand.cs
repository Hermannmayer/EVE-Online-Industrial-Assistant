using System.Globalization;
using Eve.Application.Commands;
using Eve.Application.Queries;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Commands;

/// <summary>Write a parent plan's self-made components as child plans.</summary>
/// <remarks>
/// <para>
/// Quantities come from <see cref="IPlanDecomposePreviewQuery"/>, so what gets written is
/// exactly what the dialog showed. Recomputing here would let the two disagree, and a child
/// with the wrong run count is only discovered at delivery time.
/// </para>
/// <para>
/// The INSERT lists its columns literally. Nothing from the caller reaches the SQL text --
/// the same reason <c>SqlitePlanRepository</c> keeps a whitelist; this path simply has no
/// caller-supplied column names at all.
/// </para>
/// </remarks>
public sealed class SqlitePlanDecomposeCommand : IPlanDecomposeCommand
{
    private const string InsertSql =
        "INSERT INTO user.production_plans " +
        "(product_type_id, product_name, blueprint_type_id, runs, parallels, " +
        " me_level, te_level, mat_hub, sell_hub, facility, char_name, " +
        " status, profit, margin, score, material_cost, created_at, materials_ready, " +
        " group_number, sub_level, component_parent_type_id, source_mother_ids, " +
        " mat_hangar_id, deposit_hangar_id, activity) " +
        "VALUES ($productTypeId, $productName, $blueprintTypeId, $runs, $parallels, " +
        " $meLevel, $teLevel, $matHub, $sellHub, $facility, $charName, " +
        " $status, 0, 0, 0, 0, $createdAt, 1, " +
        " $groupNumber, $subLevel, $componentParentTypeId, $sourceMotherIds, " +
        " $matHangarId, $depositHangarId, 'manufacturing');";

    private readonly EveDatabase _database;
    private readonly IPlanDecomposePreviewQuery _preview;

    /// <summary>Create the command.</summary>
    /// <param name="database">Database hub.</param>
    /// <param name="preview">Preview, used for the run counts.</param>
    public SqlitePlanDecomposeCommand(EveDatabase database, IPlanDecomposePreviewQuery preview)
    {
        ArgumentNullException.ThrowIfNull(database);
        ArgumentNullException.ThrowIfNull(preview);
        _database = database;
        _preview = preview;
    }

    /// <inheritdoc />
    public PlanDecomposeResult Decompose(long parentPlanId, IReadOnlyCollection<int>? selfMadeTypeIds = null)
    {
        if (parentPlanId <= 0)
        {
            return PlanDecomposeResult.Fail("no_id", "计划无 id");
        }

        var preview = _preview.Preview(parentPlanId, selfMadeTypeIds);
        var buildable = preview.Children.Where(child => child.HasBlueprint && child.Runs > 0).ToList();

        if (buildable.Count == 0)
        {
            return PlanDecomposeResult.Fail(
                "nothing_to_build",
                preview.Notes.Count > 0
                    ? string.Join("；", preview.Notes)
                    : "没有可自制的组件。");
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var transaction = scope.Connection.BeginTransaction();

            var parent = LoadParent(scope, transaction, parentPlanId);
            if (parent is null)
            {
                transaction.Rollback();
                return PlanDecomposeResult.Fail("not_found", "父计划不存在");
            }

            // 已经有子项就拒绝：再建一套会让同一父项的材料需求翻倍，
            // 而那个现象要等到下线算成本时才暴露。
            if (CountChildren(scope, transaction, parentPlanId) > 0)
            {
                transaction.Rollback();
                return PlanDecomposeResult.Fail(
                    "already_decomposed",
                    "该计划已经有子项。请先删除旧子项再重新拆解。");
            }

            var createdAt = DateTime.UtcNow.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
            var created = new List<long>(buildable.Count);

            foreach (var child in buildable)
            {
                using var command = scope.CreateCommand(InsertSql);
                command.Transaction = transaction;
                command.Parameters.AddWithValue("$productTypeId", child.MaterialTypeId);
                command.Parameters.AddWithValue("$productName", child.Name);
                command.Parameters.AddWithValue("$blueprintTypeId", DBNull.Value);
                command.Parameters.AddWithValue("$runs", child.Runs);
                command.Parameters.AddWithValue("$parallels", 1);
                command.Parameters.AddWithValue("$meLevel", 0);
                command.Parameters.AddWithValue("$teLevel", 0);
                command.Parameters.AddWithValue("$matHub", parent.MatHub);
                command.Parameters.AddWithValue("$sellHub", parent.SellHub);
                command.Parameters.AddWithValue("$facility", parent.Facility);
                command.Parameters.AddWithValue("$charName", parent.CharacterName);
                command.Parameters.AddWithValue("$status", "pending");
                command.Parameters.AddWithValue("$createdAt", createdAt);
                command.Parameters.AddWithValue("$groupNumber", parent.GroupNumber);
                command.Parameters.AddWithValue("$subLevel", parent.SubLevel + 1);
                command.Parameters.AddWithValue("$componentParentTypeId", parent.ProductTypeId);
                command.Parameters.AddWithValue("$sourceMotherIds", parentPlanId.ToString(CultureInfo.InvariantCulture));
                command.Parameters.AddWithValue(
                    "$matHangarId",
                    parent.MatHangarId is { } mat ? mat : DBNull.Value);
                command.Parameters.AddWithValue(
                    "$depositHangarId",
                    parent.DepositHangarId is { } deposit ? deposit : DBNull.Value);

                command.ExecuteNonQuery();

                using var idCommand = scope.CreateCommand("SELECT last_insert_rowid()");
                idCommand.Transaction = transaction;
                created.Add(Convert.ToInt64(idCommand.ExecuteScalar() ?? 0L, CultureInfo.InvariantCulture));
            }

            transaction.Commit();

            var totalRuns = buildable.Sum(child => child.Runs);
            return PlanDecomposeResult.Success(
                "ok",
                $"已生成 {created.Count} 条子计划，合计 {totalRuns} 轮。",
                created);
        }
        catch (SqliteException ex)
        {
            return PlanDecomposeResult.Fail("write_failed", "拆解失败（数据库错误）：" + ex.Message);
        }
    }

    private static ParentContext? LoadParent(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        long planId)
    {
        using var command = scope.CreateCommand(
            "SELECT product_type_id, COALESCE(mat_hub, ''), COALESCE(sell_hub, ''), " +
            "COALESCE(facility, ''), COALESCE(char_name, ''), " +
            "COALESCE(group_number, 0), COALESCE(sub_level, 0), " +
            "mat_hangar_id, deposit_hangar_id " +
            "FROM user.production_plans WHERE id = $id");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$id", planId);

        using var reader = command.ExecuteReader();
        if (!reader.Read())
        {
            return null;
        }

        return new ParentContext(
            reader.GetInt32(0),
            reader.GetString(1),
            reader.GetString(2),
            reader.GetString(3),
            reader.GetString(4),
            reader.GetInt32(5),
            reader.GetInt32(6),
            reader.IsDBNull(7) ? null : reader.GetInt64(7),
            reader.IsDBNull(8) ? null : reader.GetInt64(8));
    }

    private static long CountChildren(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        long parentPlanId)
    {
        using var command = scope.CreateCommand(
            "SELECT COUNT(*) FROM user.production_plans " +
            "WHERE source_mother_ids = $id AND component_parent_type_id IS NOT NULL");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$id", parentPlanId.ToString(CultureInfo.InvariantCulture));
        return Convert.ToInt64(command.ExecuteScalar() ?? 0L, CultureInfo.InvariantCulture);
    }

    private sealed record ParentContext(
        int ProductTypeId,
        string MatHub,
        string SellHub,
        string Facility,
        string CharacterName,
        int GroupNumber,
        int SubLevel,
        long? MatHangarId,
        long? DepositHangarId);
}
