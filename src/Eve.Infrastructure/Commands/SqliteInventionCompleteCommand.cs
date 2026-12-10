using System.Globalization;
using Eve.Application.Commands;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Commands;

/// <summary>Record an invention outcome and write the resulting copies.</summary>
/// <remarks>
/// <para>
/// Everything happens in one transaction: a plan marked completed without its copies leaves
/// the player with nothing to show for the job, and orphan copies attached to a plan that is
/// still "running" get delivered twice.
/// </para>
/// <para>
/// Successes may exceed nothing but the plan's own run count. A number larger than the runs
/// attempted is a typo, and accepting it would create blueprints out of thin air.
/// </para>
/// </remarks>
public sealed class SqliteInventionCompleteCommand : IInventionCompleteCommand
{
    private readonly EveDatabase _database;

    /// <summary>Create the command.</summary>
    /// <param name="database">Database hub.</param>
    public SqliteInventionCompleteCommand(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public InventionCompleteResult Complete(
        long planId,
        int successes,
        int runsPerCopy,
        int meLevel,
        int teLevel,
        long? hangarId = null)
    {
        if (planId <= 0)
        {
            return InventionCompleteResult.Fail("no_id", "计划无 id");
        }

        if (successes < 0)
        {
            return InventionCompleteResult.Fail("bad_successes", "成功次数不能为负");
        }

        if (runsPerCopy <= 0)
        {
            return InventionCompleteResult.Fail("bad_runs", "每张拷贝的流程数至少为 1");
        }

        if (meLevel is < 0 or > 10)
        {
            return InventionCompleteResult.Fail("bad_me", "ME 等级应在 0-10 之间");
        }

        if (teLevel is < 0 or > 20)
        {
            return InventionCompleteResult.Fail("bad_te", "TE 等级应在 0-20 之间");
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var transaction = scope.Connection.BeginTransaction();

            var plan = LoadPlan(scope, transaction, planId);
            if (plan is null)
            {
                transaction.Rollback();
                return InventionCompleteResult.Fail("not_found", "计划不存在");
            }

            if (!string.Equals(plan.Activity, "invention", StringComparison.OrdinalIgnoreCase))
            {
                transaction.Rollback();
                return InventionCompleteResult.Fail(
                    "not_invention",
                    $"这条计划的活动是「{plan.Activity}」，不是发明");
            }

            if (!string.Equals(plan.Status, "ready", StringComparison.Ordinal) &&
                !string.Equals(plan.Status, "in_progress", StringComparison.Ordinal) &&
                !string.Equals(plan.Status, "running", StringComparison.Ordinal))
            {
                transaction.Rollback();
                return InventionCompleteResult.Fail(
                    "not_ready",
                    $"计划状态是「{plan.Status}」，还没到能录入结果的程度");
            }

            if (successes > plan.Runs)
            {
                transaction.Rollback();
                return InventionCompleteResult.Fail(
                    "too_many_successes",
                    $"成功 {successes} 次超过了本计划的 {plan.Runs} 次尝试");
            }

            var target = hangarId is > 0 ? hangarId.Value : plan.DepositHangarId ?? 0;
            if (target <= 0)
            {
                transaction.Rollback();
                return InventionCompleteResult.Fail(
                    "no_hangar",
                    "没有可用的机库存放拷贝，请先给计划设置产出机库");
            }

            if (plan.BlueprintTypeId is not > 0)
            {
                transaction.Rollback();
                return InventionCompleteResult.Fail(
                    "no_blueprint",
                    "计划上没有记录发明产出的蓝图类型，无法生成拷贝");
            }

            var created = new List<long>(successes);
            for (var index = 0; index < successes; index++)
            {
                using var insert = scope.CreateCommand(
                    "INSERT INTO user.user_blueprints " +
                    "(hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes, cost_per_run) " +
                    "VALUES ($hangar, $blueprint, 0, $me, $te, $runs, 1, $notes, 0)");
                insert.Transaction = transaction;
                insert.Parameters.AddWithValue("$hangar", target);
                insert.Parameters.AddWithValue("$blueprint", plan.BlueprintTypeId.Value);
                insert.Parameters.AddWithValue("$me", meLevel);
                insert.Parameters.AddWithValue("$te", teLevel);
                insert.Parameters.AddWithValue("$runs", runsPerCopy);
                insert.Parameters.AddWithValue("$notes", "由发明计划 " + planId.ToString(CultureInfo.InvariantCulture) + " 产出");
                insert.ExecuteNonQuery();

                using var idCommand = scope.CreateCommand("SELECT last_insert_rowid()");
                idCommand.Transaction = transaction;
                created.Add(Convert.ToInt64(idCommand.ExecuteScalar() ?? 0L, CultureInfo.InvariantCulture));
            }

            var now = DateTime.UtcNow.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
            using (var update = scope.CreateCommand(
                "UPDATE user.production_plans " +
                "SET status = 'completed', completed_at = COALESCE(completed_at, $now), actual_output_runs = $successes " +
                "WHERE id = $id"))
            {
                update.Transaction = transaction;
                update.Parameters.AddWithValue("$now", now);
                update.Parameters.AddWithValue("$successes", successes);
                update.Parameters.AddWithValue("$id", planId);
                update.ExecuteNonQuery();
            }

            transaction.Commit();

            return InventionCompleteResult.Success(
                "ok",
                successes == 0
                    ? "已记录：本次发明全部失败，没有生成拷贝。"
                    : $"已记录 {successes} 次成功，写入 {created.Count} 张拷贝（每张 {runsPerCopy} 流程）。",
                created);
        }
        catch (SqliteException ex)
        {
            return InventionCompleteResult.Fail("write_failed", "录入失败（数据库错误）：" + ex.Message);
        }
    }

    private static InventionPlan? LoadPlan(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        long planId)
    {
        using var command = scope.CreateCommand(
            "SELECT COALESCE(activity, ''), COALESCE(status, ''), runs, blueprint_type_id, deposit_hangar_id " +
            "FROM user.production_plans WHERE id = $id");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$id", planId);

        using var reader = command.ExecuteReader();
        if (!reader.Read())
        {
            return null;
        }

        return new InventionPlan(
            reader.GetString(0),
            reader.GetString(1),
            reader.IsDBNull(2) ? 0 : reader.GetInt32(2),
            reader.IsDBNull(3) ? null : reader.GetInt32(3),
            reader.IsDBNull(4) ? null : reader.GetInt64(4));
    }

    private sealed record InventionPlan(
        string Activity,
        string Status,
        int Runs,
        int? BlueprintTypeId,
        long? DepositHangarId);
}
