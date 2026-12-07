using System.Globalization;
using Eve.Application.Commands;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Commands;

/// <summary>生产计划写入的 SQLite 实现。**只写 user 库**。</summary>
/// <remarks>
/// <para>
/// 每次写操作都在显式事务里完成：<see cref="EveDatabase.Acquire"/> 的连接是跨调用复用的，
/// 一旦中途失败而没有回滚，后续操作会看到半截数据。v1 用 <c>with db.connect(...)</c> 的
/// contextmanager 做同样的事，语义保持一致。
/// </para>
/// <para>
/// 列名无法参数化（SQLite 的限制），所以 <c>Update</c> 的列名必须过白名单；
/// 值是参数化绑定的，不存在拼接注入。
/// </para>
/// </remarks>
public sealed class SqlitePlanRepository : IPlanRepository
{
    private const string InsertSql =
        "INSERT INTO user.production_plans " +
        "(product_type_id, product_name, blueprint_type_id, runs, parallels, " +
        " me_level, te_level, mat_hub, sell_hub, facility, char_name, " +
        " status, profit, margin, score, material_cost, created_at, materials_ready) " +
        "VALUES ($productTypeId, $productName, $blueprintTypeId, $runs, $parallels, " +
        " $meLevel, $teLevel, $matHub, $sellHub, $facility, $charName, " +
        " $status, $profit, $margin, $score, $materialCost, $createdAt, 1)";

    private readonly EveDatabase _database;

    /// <summary>创建写入实现。</summary>
    /// <param name="database">连接工厂。</param>
    public SqlitePlanRepository(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public long Create(CreatePlanCommand command)
    {
        ArgumentNullException.ThrowIfNull(command);

        using var scope = _database.Acquire(DatabaseAlias.User);
        using var transaction = scope.Connection.BeginTransaction();
        using var sql = scope.CreateCommand(InsertSql);
        sql.Transaction = transaction;

        sql.Parameters.AddWithValue("$productTypeId", command.ProductTypeId);
        sql.Parameters.AddWithValue("$productName", command.ProductName);
        sql.Parameters.AddWithValue("$blueprintTypeId", (object?)command.BlueprintTypeId ?? DBNull.Value);
        sql.Parameters.AddWithValue("$runs", Math.Max(1, command.Runs));
        sql.Parameters.AddWithValue("$parallels", Math.Max(1, command.Parallels));
        sql.Parameters.AddWithValue("$meLevel", command.MeLevel);
        sql.Parameters.AddWithValue("$teLevel", command.TeLevel);
        sql.Parameters.AddWithValue("$matHub", command.MaterialHub);
        sql.Parameters.AddWithValue("$sellHub", command.SellHub);
        sql.Parameters.AddWithValue("$facility", command.Facility);
        sql.Parameters.AddWithValue("$charName", command.CharacterName);
        sql.Parameters.AddWithValue("$status", command.Status);
        sql.Parameters.AddWithValue("$profit", command.Profit);
        sql.Parameters.AddWithValue("$margin", command.Margin);
        sql.Parameters.AddWithValue("$score", command.Score);
        sql.Parameters.AddWithValue("$materialCost", command.MaterialCost);
        sql.Parameters.AddWithValue("$createdAt", DateTimeOffset.UtcNow.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture));

        sql.ExecuteNonQuery();

        using var idCommand = scope.CreateCommand("SELECT last_insert_rowid()");
        idCommand.Transaction = transaction;
        var newId = Convert.ToInt64(idCommand.ExecuteScalar(), CultureInfo.InvariantCulture);
        transaction.Commit();
        return newId;
    }

    /// <inheritdoc />
    public bool Update(long planId, IReadOnlyDictionary<string, object?> fields)
    {
        ArgumentNullException.ThrowIfNull(fields);
        if (fields.Count == 0)
        {
            return false;
        }

        // 白名单是安全边界，不是可选项：列名要拼进 SQL，不做检查就等于把 SQL 注入权交给调用方。
        foreach (var key in fields.Keys)
        {
            if (!CreatePlanCommand.UpdatableFields.Contains(key))
            {
                throw new ArgumentException($"列名不在允许更新列表里：{key}", nameof(fields));
            }
        }

        using var scope = _database.Acquire(DatabaseAlias.User);
        using var transaction = scope.Connection.BeginTransaction();

        var assignments = string.Join(", ", fields.Keys.Select((key, index) => $"{key} = $v{index}"));
        using var command = scope.CreateCommand($"UPDATE user.production_plans SET {assignments} WHERE id = $id");
        command.Transaction = transaction;

        var parameterIndex = 0;
        foreach (var value in fields.Values)
        {
            command.Parameters.AddWithValue("$v" + parameterIndex++, ToDbValue(value));
        }

        command.Parameters.AddWithValue("$id", planId);
        var affected = command.ExecuteNonQuery();
        transaction.Commit();
        return affected > 0;
    }

    /// <inheritdoc />
    public bool Delete(long planId)
    {
        using var scope = _database.Acquire(DatabaseAlias.User);
        using var transaction = scope.Connection.BeginTransaction();
        using var command = scope.CreateCommand("DELETE FROM user.production_plans WHERE id = $id");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$id", planId);

        var affected = command.ExecuteNonQuery();
        transaction.Commit();
        return affected > 0;
    }

    /// <summary>把 CLR 值转成 SQLite 能绑定的值；null 走 DBNull。</summary>
    private static object ToDbValue(object? value) => value switch
    {
        null => DBNull.Value,
        string or int or long or double or float or decimal or bool or DateTimeOffset => value,
        DateTime dateTime => dateTime.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture),
        _ => throw new ArgumentException($"不支持的字段类型：{value.GetType().Name}"),
    };
}
