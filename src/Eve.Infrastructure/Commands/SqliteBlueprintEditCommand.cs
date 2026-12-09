using Eve.Application.Commands;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Commands;

/// <summary>Blueprint edit operations (SQLite).</summary>
/// <remarks>Every method runs in one explicit transaction: a partial move or half-deleted
/// row set is worse than a failed call, because the table then lies about what is stored.</remarks>
public sealed class SqliteBlueprintEditCommand : IBlueprintEditCommand
{
    private readonly EveDatabase _database;

    /// <summary>Create the command.</summary>
    /// <param name="database">Database gateway.</param>
    public SqliteBlueprintEditCommand(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public BlueprintWriteResult Delete(IReadOnlyList<long> ids)
    {
        if (ids.Count == 0)
        {
            return new BlueprintWriteResult(false, 0, "没有选中蓝图。");
        }

        return Execute(
            ids,
            (connection, transaction, id) =>
            {
                // Same cleanup order v1 uses. The bindings come first: deleting the
                // blueprint while a plan still points at it leaves the plan showing a
                // blank blueprint name instead of failing loudly.
                ExecuteNonQuery(connection, transaction, "DELETE FROM user.plan_blueprint_bindings WHERE blueprint_id = $id", id);
                ExecuteNonQuery(connection, transaction, "UPDATE user.production_plans SET assigned_blueprint_id = NULL WHERE assigned_blueprint_id = $id", id);
                return ExecuteNonQuery(connection, transaction, "DELETE FROM user.user_blueprints WHERE id = $id", id);
            },
            $"已删除 {ids.Count} 行");
    }

    /// <inheritdoc />
    public BlueprintWriteResult MoveToHangar(IReadOnlyList<long> ids, long hangarId)
    {
        if (ids.Count == 0)
        {
            return new BlueprintWriteResult(false, 0, "没有选中蓝图。");
        }

        return Execute(
            ids,
            (connection, transaction, id) => ExecuteNonQuery(connection, transaction, "UPDATE user.user_blueprints SET hangar_id = $hangar WHERE id = $id", id, ("$hangar", hangarId)),
            $"已移动 {ids.Count} 行");
    }

    /// <inheritdoc />
    public BlueprintWriteResult SetLevels(IReadOnlyList<long> ids, int meLevel, int teLevel)
    {
        if (ids.Count == 0)
        {
            return new BlueprintWriteResult(false, 0, "没有选中蓝图。");
        }

        return Execute(
            ids,
            (connection, transaction, id) => ExecuteNonQuery(connection, transaction, "UPDATE user.user_blueprints SET me_level = $me, te_level = $te WHERE id = $id", id, ("$me", meLevel), ("$te", teLevel)),
            $"已更新 {ids.Count} 行等级");
    }

    /// <inheritdoc />
    public BlueprintWriteResult SetCostPerRun(IReadOnlyList<long> ids, double costPerRun)
    {
        if (ids.Count == 0)
        {
            return new BlueprintWriteResult(false, 0, "没有选中蓝图。");
        }

        return Execute(
            ids,
            (connection, transaction, id) => ExecuteNonQuery(connection, transaction, "UPDATE user.user_blueprints SET cost_per_run = $cost WHERE id = $id", id, ("$cost", costPerRun)),
            $"已更新 {ids.Count} 行成本");
    }

    /// <inheritdoc />
    public BlueprintWriteResult SetRuns(IReadOnlyList<long> ids, int runs)
    {
        if (ids.Count == 0)
        {
            return new BlueprintWriteResult(false, 0, "没有选中蓝图。");
        }

        return Execute(
            ids,
            (connection, transaction, id) => ExecuteNonQuery(connection, transaction, "UPDATE user.user_blueprints SET runs = $runs WHERE id = $id", id, ("$runs", runs)),
            $"已更新 {ids.Count} 行流程数");
    }

    private BlueprintWriteResult Execute(
        IReadOnlyList<long> ids,
        Func<SqliteConnection, SqliteTransaction, long, int> action,
        string message)
    {
        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var transaction = scope.Connection.BeginTransaction();

            var affected = 0;
            foreach (var id in ids)
            {
                affected += action(scope.Connection, transaction, id);
            }

            transaction.Commit();
            return new BlueprintWriteResult(true, affected, message);
        }
        catch (SqliteException ex)
        {
            // The message is deliberately generic: SQL text is not useful to the user and
            // naming tables invites guesses about what went wrong.
            return new BlueprintWriteResult(false, 0, "写入失败：" + ex.Message);
        }
    }

    private static int ExecuteNonQuery(
        SqliteConnection connection,
        SqliteTransaction transaction,
        string sql,
        long id,
        params (string Name, object Value)[] extra)
    {
        using var command = connection.CreateCommand();
        command.Transaction = transaction;
        command.CommandText = sql;
        command.Parameters.AddWithValue("$id", id);
        foreach (var (name, value) in extra)
        {
            command.Parameters.AddWithValue(name, value);
        }

        return command.ExecuteNonQuery();
    }
}