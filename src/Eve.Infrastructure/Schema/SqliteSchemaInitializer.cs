using Eve.Application.Schema;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Logging;

namespace Eve.Infrastructure.Schema;

/// <summary>Idempotent creation of all four SQLite database schemas (user, mkt, ref, bp).</summary>
/// <param name="database">Connection factory.</param>
/// <param name="logger">Logger.</param>
public sealed class SqliteSchemaInitializer(EveDatabase database, ILogger<SqliteSchemaInitializer> logger) : ISchemaInitializer
{
    private static readonly string[] CreateStatements =
    [
        // ── user.db ──
        "CREATE TABLE IF NOT EXISTS user.hangars (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, notes TEXT DEFAULT '', solar_system_id INTEGER DEFAULT NULL, facility_type TEXT DEFAULT NULL, facility_tax REAL DEFAULT NULL, rigs TEXT DEFAULT NULL)",
        "CREATE TABLE IF NOT EXISTS user.inventory_items (id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER NOT NULL DEFAULT 1, type_id INTEGER NOT NULL, quantity INTEGER NOT NULL DEFAULT 0, cost_price REAL DEFAULT 0, created_at TEXT)",
        "CREATE TABLE IF NOT EXISTS user.user_blueprints (id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER NOT NULL DEFAULT 1, blueprint_type_id INTEGER NOT NULL, is_bpo INTEGER NOT NULL DEFAULT 1, me_level INTEGER NOT NULL DEFAULT 0, te_level INTEGER NOT NULL DEFAULT 0, runs INTEGER NOT NULL DEFAULT 1, quantity INTEGER NOT NULL DEFAULT 1, notes TEXT DEFAULT '', cost_per_run REAL DEFAULT 0)",
        "CREATE TABLE IF NOT EXISTS user.production_plans (id INTEGER PRIMARY KEY AUTOINCREMENT, product_type_id INTEGER NOT NULL DEFAULT 0, product_name TEXT, blueprint_type_id INTEGER, runs INTEGER DEFAULT 1, parallels INTEGER DEFAULT 1, me_level INTEGER DEFAULT 0, te_level INTEGER DEFAULT 0, mat_hub TEXT DEFAULT 'Jita', sell_hub TEXT DEFAULT 'Jita', facility TEXT DEFAULT '', char_name TEXT DEFAULT '', status TEXT DEFAULT 'pending', profit REAL DEFAULT 0, margin REAL DEFAULT 0, score REAL DEFAULT 0, material_cost REAL DEFAULT 0, created_at TEXT, started_at TEXT, completed_at TEXT, iskph REAL DEFAULT 0, notes TEXT DEFAULT '', group_number INTEGER DEFAULT 0, sub_level INTEGER DEFAULT 0, output_location TEXT DEFAULT '', market_margin REAL DEFAULT 0, personal_margin REAL DEFAULT 0, daily_output REAL DEFAULT 0, materials_ready INTEGER DEFAULT 0, calculated_time REAL DEFAULT 0, facility_cost_mult REAL DEFAULT 1.0, deposit_hangar_id INTEGER DEFAULT NULL, deposited INTEGER DEFAULT 0, assigned_blueprint_id INTEGER DEFAULT NULL, mat_hangar_id INTEGER DEFAULT NULL, material_short TEXT DEFAULT '', solar_system_id INTEGER DEFAULT NULL, deducted_materials TEXT DEFAULT '', source_mother_ids TEXT DEFAULT '', component_parent_type_id INTEGER DEFAULT NULL, demand INTEGER DEFAULT 0, material_cost_snapshot TEXT DEFAULT '', activity TEXT DEFAULT 'manufacturing', decryptor_type_id INTEGER DEFAULT NULL, success_rate REAL DEFAULT NULL, research_target_level INTEGER DEFAULT 0, actual_output_runs INTEGER DEFAULT NULL, bp_attempt_short INTEGER DEFAULT NULL, subitem_cost_snapshot TEXT DEFAULT '')",
        "CREATE TABLE IF NOT EXISTS user.plan_blueprint_bindings (plan_id INTEGER NOT NULL, blueprint_id INTEGER NOT NULL, runs_used INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (plan_id, blueprint_id))",
        "CREATE TABLE IF NOT EXISTS user.open_orders (order_id INTEGER PRIMARY KEY, is_buy INTEGER DEFAULT 0, price REAL DEFAULT 0, volume_total INTEGER DEFAULT 0, volume_remain INTEGER DEFAULT 0, location_id INTEGER DEFAULT 0, location_name TEXT DEFAULT '', type_id INTEGER DEFAULT 0, type_name TEXT DEFAULT '', issued TEXT DEFAULT '', duration INTEGER DEFAULT 0, imported_at TEXT NOT NULL DEFAULT (datetime('now','localtime')), char_id INTEGER DEFAULT 0, is_corp INTEGER DEFAULT 0)",
        "CREATE TABLE IF NOT EXISTS user.asset_snapshots (id INTEGER PRIMARY KEY AUTOINCREMENT, snap_date TEXT NOT NULL UNIQUE, total REAL DEFAULT 0, orders REAL DEFAULT 0, inventory REAL DEFAULT 0, wallet REAL DEFAULT 0, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')), line_value REAL DEFAULT 0)",
        "CREATE TABLE IF NOT EXISTS user.esi_tokens (character_id INTEGER PRIMARY KEY, character_name TEXT NOT NULL, refresh_token TEXT NOT NULL, access_token TEXT, access_expires_at TEXT, updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))",
        "CREATE TABLE IF NOT EXISTS user.watchlist_items (id INTEGER PRIMARY KEY AUTOINCREMENT, type_id INTEGER NOT NULL, region_id INTEGER NOT NULL DEFAULT 10000002, note TEXT, price_threshold_buy REAL, price_threshold_sell REAL, last_buy_price REAL, last_sell_price REAL, created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')), added_price REAL DEFAULT NULL)",
        "CREATE TABLE IF NOT EXISTS user.user_skills (skill_type_id INTEGER PRIMARY KEY, level INTEGER DEFAULT 5)",

        // ── mkt.db ──
        "CREATE TABLE IF NOT EXISTS mkt.market_prices (type_id INTEGER NOT NULL, region_id INTEGER NOT NULL, buy_price REAL, sell_price REAL, adjusted_price REAL DEFAULT 0.0, buy_volume BIGINT DEFAULT 0, sell_volume BIGINT DEFAULT 0, fetch_time TIMESTAMP NOT NULL DEFAULT (datetime('now')), PRIMARY KEY (type_id, region_id))",
        "CREATE TABLE IF NOT EXISTS mkt.price_history (type_id INTEGER NOT NULL, region_id INTEGER NOT NULL, date TEXT NOT NULL, average REAL NOT NULL, highest REAL NOT NULL DEFAULT 0, lowest REAL NOT NULL DEFAULT 0, volume INTEGER NOT NULL DEFAULT 0, order_count INTEGER NOT NULL DEFAULT 0, fetched_at TEXT NOT NULL, etag TEXT, PRIMARY KEY (type_id, region_id, date))",
        "CREATE TABLE IF NOT EXISTS mkt.public_contracts (contract_id INTEGER PRIMARY KEY, region_id INTEGER NOT NULL DEFAULT 10000002, type TEXT NOT NULL DEFAULT '', title TEXT, price REAL DEFAULT 0, buyout REAL DEFAULT 0, reward REAL DEFAULT 0, collateral REAL DEFAULT 0, volume REAL DEFAULT 0, days_to_complete INTEGER DEFAULT 0, issuer_id INTEGER, issuer_corporation_id INTEGER, date_issued TEXT, date_expired TEXT, start_location_id INTEGER, end_location_id INTEGER, for_corporation INTEGER DEFAULT 0, fetch_time TEXT NOT NULL DEFAULT '', items_fetched_at TEXT)",
        "CREATE TABLE IF NOT EXISTS mkt.contract_items (contract_id INTEGER NOT NULL, record_id INTEGER NOT NULL, item_id INTEGER, type_id INTEGER NOT NULL, quantity INTEGER NOT NULL, is_blueprint_copy INTEGER DEFAULT 0, is_included INTEGER DEFAULT 1, material_efficiency INTEGER DEFAULT 0, time_efficiency INTEGER DEFAULT 0, runs INTEGER DEFAULT 1, PRIMARY KEY (contract_id, record_id))",
        "CREATE TABLE IF NOT EXISTS mkt.market_volume_snapshots (type_id INTEGER NOT NULL, region_id INTEGER NOT NULL, date TEXT NOT NULL, buy_price REAL DEFAULT 0, sell_price REAL DEFAULT 0, buy_volume BIGINT DEFAULT 0, sell_volume BIGINT DEFAULT 0, PRIMARY KEY (type_id, region_id, date))",

        // ── ref.db ──
        "CREATE TABLE IF NOT EXISTS ref.item (type_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT, group_id INTEGER, en_group_name TEXT, zh_group_name TEXT, market_group_id INTEGER, en_market_group_name TEXT, zh_market_group_name TEXT, volume REAL, iconID INTEGER, meta_group_id INTEGER, category_id INTEGER)",
        "CREATE TABLE IF NOT EXISTS ref.market_tree (market_group_id INTEGER PRIMARY KEY, parent_group_id INTEGER, en_name TEXT, zh_name TEXT, icon_id INTEGER)",
        "CREATE TABLE IF NOT EXISTS ref.region (region_id INTEGER PRIMARY KEY, region_name TEXT, zh_name TEXT)",
        "CREATE TABLE IF NOT EXISTS ref.constellation (constellation_id INTEGER PRIMARY KEY, constellation_name TEXT, region_id INTEGER)",
        "CREATE TABLE IF NOT EXISTS ref.solar_system (solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, region_id INTEGER, constellation_id INTEGER, security REAL)",
        "CREATE TABLE IF NOT EXISTS ref.station (station_id INTEGER PRIMARY KEY, station_name TEXT, solar_system_id INTEGER, operation_id INTEGER, station_type_id INTEGER, corporation_id INTEGER)",
        "CREATE TABLE IF NOT EXISTS ref.stargate (stargate_id INTEGER PRIMARY KEY, solar_system_id INTEGER, destination_system_id INTEGER)",
        "CREATE TABLE IF NOT EXISTS ref.reprocessing_materials (type_id INTEGER NOT NULL, material_type_id INTEGER NOT NULL, quantity INTEGER NOT NULL, PRIMARY KEY (type_id, material_type_id))",
        "CREATE TABLE IF NOT EXISTS ref.industry_system_costs (solar_system_id INTEGER, activity TEXT, cost_index REAL, fetch_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (solar_system_id, activity))",
        "CREATE TABLE IF NOT EXISTS ref.structure_rigs (type_id INTEGER PRIMARY KEY, mat_bonus REAL DEFAULT 0.0, time_bonus REAL DEFAULT 0.0, fetch_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP)",
        "CREATE TABLE IF NOT EXISTS ref.item_dogma (type_id INTEGER PRIMARY KEY, dogma_attrs TEXT, dogma_effects TEXT, fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)",

        // ── bp.db ──
        "CREATE TABLE IF NOT EXISTS bp.blueprint_activities (blueprint_type_id INT, activity TEXT, time INT, max_production_limit INT, PRIMARY KEY (blueprint_type_id, activity))",
        "CREATE TABLE IF NOT EXISTS bp.blueprint_materials (blueprint_type_id INT, activity TEXT, material_type_id INT, quantity INT, wastefactor INTEGER DEFAULT 10, PRIMARY KEY (blueprint_type_id, activity, material_type_id))",
        "CREATE TABLE IF NOT EXISTS bp.blueprint_products (blueprint_type_id INT, activity TEXT, product_type_id INT, quantity INT, probability REAL, PRIMARY KEY (blueprint_type_id, activity, product_type_id))",
        "CREATE TABLE IF NOT EXISTS bp.blueprint_skills (blueprint_type_id INT, activity TEXT, skill_type_id INT, level INT, PRIMARY KEY (blueprint_type_id, activity, skill_type_id))",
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

        using var scope = database.Acquire(
            DatabaseAlias.User,
            DatabaseAlias.Market,
            DatabaseAlias.Ref,
            DatabaseAlias.Blueprint);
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
