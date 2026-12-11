using Eve.Application.Schema;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Logging;

namespace Eve.Infrastructure.Schema;

/// <summary>Idempotent creation of the user and market schemas; never touches the ref database.</summary>
/// <param name="database">Connection factory.</param>
/// <param name="logger">Logger.</param>
public sealed class SqliteSchemaInitializer(EveDatabase database, ILogger<SqliteSchemaInitializer> logger) : ISchemaInitializer
{
    private static readonly string[] CreateStatements =
    [
        "CREATE TABLE IF NOT EXISTS user.hangars (id INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT '', notes TEXT, solar_system_id INTEGER, facility_type TEXT, facility_tax REAL, rigs TEXT)",
        "CREATE TABLE IF NOT EXISTS user.inventory_items (id INTEGER PRIMARY KEY, hangar_id INTEGER NOT NULL DEFAULT 1, type_id INTEGER NOT NULL, quantity INTEGER NOT NULL DEFAULT 0, cost_price REAL, created_at TEXT)",
        "CREATE TABLE IF NOT EXISTS user.user_blueprints (id INTEGER PRIMARY KEY, hangar_id INTEGER NOT NULL DEFAULT 1, blueprint_type_id INTEGER NOT NULL, is_bpo INTEGER NOT NULL DEFAULT 1, me_level INTEGER NOT NULL DEFAULT 0, te_level INTEGER NOT NULL DEFAULT 0, runs INTEGER, quantity INTEGER NOT NULL DEFAULT 1, notes TEXT, cost_per_run REAL)",
        "CREATE TABLE IF NOT EXISTS user.production_plans (id INTEGER PRIMARY KEY, deposit_hangar_id INTEGER, char_name TEXT, activity TEXT)",
        "CREATE TABLE IF NOT EXISTS user.plan_blueprint_bindings (plan_id INTEGER NOT NULL, blueprint_id INTEGER NOT NULL, runs_used INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (plan_id, blueprint_id))",
        "CREATE TABLE IF NOT EXISTS mkt.public_contracts (contract_id INTEGER PRIMARY KEY, type TEXT, items_fetched_at TEXT)",
    ];

    /// <summary>Columns added to databases created by older versions: table, column, definition.</summary>
    private static readonly (string Schema, string Table, string Column, string Definition)[] RequiredColumns =
    [
        ("user", "hangars", "rigs", "TEXT"),
        ("user", "production_plans", "deposit_hangar_id", "INTEGER"),
        ("user", "production_plans", "char_name", "TEXT"),
        ("user", "production_plans", "activity", "TEXT"),
        ("mkt", "public_contracts", "items_fetched_at", "TEXT"),
    ];

    /// <inheritdoc />
    public Task EnsureInitializedAsync(CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();

        using var scope = database.Acquire(DatabaseAlias.User, DatabaseAlias.Market);
        var connection = scope.Connection;

        foreach (var sql in CreateStatements)
        {
            Execute(connection, sql);
        }

        foreach (var (schema, table, column, definition) in RequiredColumns)
        {
            if (!HasColumn(connection, schema, table, column))
            {
                Execute(connection, $"ALTER TABLE {schema}.{table} ADD COLUMN {column} {definition}");
                logger.LogInformation("补齐列 {Schema}.{Table}.{Column}", schema, table, column);
            }
        }

        Execute(connection, "INSERT INTO user.hangars (id, name) SELECT 1, '默认机库' WHERE NOT EXISTS (SELECT 1 FROM user.hangars)");

        return Task.CompletedTask;
    }

    private static void Execute(SqliteConnection connection, string sql)
    {
        using var command = connection.CreateCommand();
        command.CommandText = sql;
        command.ExecuteNonQuery();
    }

    private static bool HasColumn(SqliteConnection connection, string schema, string table, string column)
    {
        using var command = connection.CreateCommand();
        command.CommandText = $"PRAGMA {schema}.table_info({table})";
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            if (string.Equals(reader.GetString(1), column, StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
        }

        return false;
    }
}
