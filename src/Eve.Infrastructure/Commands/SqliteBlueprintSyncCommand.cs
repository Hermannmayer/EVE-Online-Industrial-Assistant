using Eve.Application.Commands;
using Eve.Domain.Blueprints;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Commands;

/// <summary>Blueprint sync writer (SQLite).</summary>
/// <remarks>Writes user.user_blueprints only, in one transaction.</remarks>
public sealed class SqliteBlueprintSyncCommand : IBlueprintSyncCommand
{
    private readonly EveDatabase _database;

    /// <summary>Create the command.</summary>
    /// <param name="database">Database.</param>
    public SqliteBlueprintSyncCommand(EveDatabase database) => _database = database;

    /// <inheritdoc />
    public BlueprintSyncResult Apply(
        int hangarId,
        IReadOnlyList<BlueprintSyncGroup> groups,
        BlueprintSyncMode mode = BlueprintSyncMode.Full)
    {
        ArgumentNullException.ThrowIfNull(groups);

        // Occupancy must be read BEFORE the write transaction: the connection is shared,
        // so opening another one inside the transaction would reuse it and commit early.
        var occupied = LoadOccupiedBlueprintIds();

        var added = 0;
        var updated = 0;
        var removed = 0;
        var blocked = 0;

        using var scope = _database.Acquire(DatabaseAlias.User);
        using var transaction = scope.Connection.BeginTransaction();

        foreach (var group in groups)
        {
            var units = mode == BlueprintSyncMode.Incremental
                ? BuildIncrementalUnits(group)
                : BuildTargetUnits(group);

            foreach (var operation in BlueprintSync.PlanGroupSync(group.ExistingRows, units))
            {
                switch (operation.Kind)
                {
                    case BlueprintSyncOperationKind.Update:
                        Update(scope, operation.Id, operation.Runs, operation.Quantity);
                        updated++;
                        break;

                    case BlueprintSyncOperationKind.Delete:
                        if (occupied.Contains(operation.Id))
                        {
                            // Removing it would silently drop the plan's binding.
                            blocked++;
                            break;
                        }

                        if (Delete(scope, operation.Id))
                        {
                            removed++;
                        }

                        break;

                    case BlueprintSyncOperationKind.Insert:
                        Add(scope, hangarId, group, operation.Runs);
                        added++;
                        break;

                    default:
                        break;
                }
            }
        }

        transaction.Commit();

        var message = $"新增 {added} 张，更新 {updated} 张，移除 {removed} 张";
        if (blocked > 0)
        {
            message += $"；{blocked} 张因被在产计划占用而保留";
        }

        return new BlueprintSyncResult(added, updated, removed, blocked, message);
    }

    /// <summary>Units for a full sync: the caller's target, clamped to what the paste supports.</summary>
    /// <param name="group">Group.</param>
    /// <returns>One entry per copy.</returns>
    /// <remarks>
    /// Extra entries beyond the paste default to 0 runs so the plan can still add copies
    /// the user asked for without inventing run counts.
    /// </remarks>
    private static List<int> BuildTargetUnits(BlueprintSyncGroup group)
    {
        var target = Math.Max(group.TargetQuantity, 0);
        var units = new List<int>(target);
        for (var i = 0; i < target; i++)
        {
            units.Add(i < group.ClipRuns.Count ? group.ClipRuns[i] : 0);
        }

        return units;
    }

    /// <summary>Units for an incremental sync: everything stored plus everything pasted.</summary>
    /// <param name="group">Group.</param>
    /// <returns>One entry per copy.</returns>
    /// <remarks>
    /// Each stored row contributes at least one copy: a quantity of 0 would otherwise make
    /// the row vanish from the planned units and be deleted by an operation that was only
    /// supposed to add.
    /// </remarks>
    private static List<int> BuildIncrementalUnits(BlueprintSyncGroup group)
    {
        var units = new List<int>();
        foreach (var row in group.ExistingRows)
        {
            var copies = Math.Max(row.Quantity, 1);
            for (var i = 0; i < copies; i++)
            {
                units.Add(row.Runs);
            }
        }

        units.AddRange(group.ClipRuns);
        return units;
    }

    private HashSet<long> LoadOccupiedBlueprintIds()
    {
        var result = new HashSet<long>();
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User);
        using var command = scope.CreateCommand("""
            SELECT DISTINCT b.blueprint_id
            FROM user.plan_blueprint_bindings b
            JOIN user.production_plans p ON p.id = b.plan_id
            WHERE lower(coalesce(p.status, '')) NOT IN ('completed', 'done', 'cancelled')
            """);

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            if (!reader.IsDBNull(0))
            {
                result.Add(reader.GetInt64(0));
            }
        }

        return result;
    }

    private static void Update(EveConnectionScope scope, long rowId, int runs, int quantity)
    {
        using var command = scope.CreateCommand(
            "UPDATE user.user_blueprints SET runs = $runs, quantity = $qty WHERE id = $id");
        command.Parameters.AddWithValue("$runs", runs);
        command.Parameters.AddWithValue("$qty", Math.Max(quantity, 1));
        command.Parameters.AddWithValue("$id", rowId);
        command.ExecuteNonQuery();
    }

    private static bool Delete(EveConnectionScope scope, long rowId)
    {
        using var command = scope.CreateCommand("DELETE FROM user.user_blueprints WHERE id = $id");
        command.Parameters.AddWithValue("$id", rowId);
        return command.ExecuteNonQuery() > 0;
    }

    private static void Add(
        EveConnectionScope scope,
        int hangarId,
        BlueprintSyncGroup group,
        int runs)
    {
        using var command = scope.CreateCommand("""
            INSERT INTO user.user_blueprints
                (hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes, cost_per_run)
            VALUES ($hangar, $bp, $bpo, $me, $te, $runs, 1, '', 0)
            """);
        command.Parameters.AddWithValue("$hangar", hangarId);
        command.Parameters.AddWithValue("$bp", group.BlueprintTypeId);
        command.Parameters.AddWithValue("$bpo", group.IsBpo ? 1 : 0);
        command.Parameters.AddWithValue("$me", group.MeLevel);
        command.Parameters.AddWithValue("$te", group.TeLevel);
        command.Parameters.AddWithValue("$runs", runs);
        command.ExecuteNonQuery();
    }
}