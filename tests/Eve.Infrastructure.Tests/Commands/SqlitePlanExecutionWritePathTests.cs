using Eve.Domain.Plans;
using Eve.Infrastructure.Commands;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;
using Xunit;

namespace Eve.Infrastructure.Tests.Commands;

/// <summary>Write-path roundtrip tests for <see cref="SqlitePlanExecutionCommand"/>.</summary>
public sealed class SqlitePlanExecutionWritePathTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "eve-plan-exec-" + Guid.NewGuid().ToString("N"));

    /// <summary>Creates the temp directory.</summary>
    public SqlitePlanExecutionWritePathTests() => Directory.CreateDirectory(_dir);

    /// <inheritdoc />
    public void Dispose()
    {
        SqliteConnection.ClearAllPools();
        try
        {
            Directory.Delete(_dir, recursive: true);
        }
        catch (IOException)
        {
            // Temp files still locked by SQLite; the OS temp cleaner will remove them.
        }
    }

    private EveDatabase CreateSeededDatabase()
    {
        var paths = new EveDatabasePaths(
            Path.Combine(_dir, "reference.db"),
            Path.Combine(_dir, "market.db"),
            Path.Combine(_dir, "user.db"),
            Path.Combine(_dir, "blueprint.db"));

        // Seed bp.db with a simple 1-material manufacturing recipe (type 587 = Rifter, blueprint 687, mat 34 = Tritanium x 100).
        using (var bpConn = new SqliteConnection($"Data Source={paths.Blueprint}"))
        {
            bpConn.Open();
            using var cmd = bpConn.CreateCommand();
            cmd.CommandText =
                """
                CREATE TABLE blueprint_products (blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER, quantity INTEGER);
                CREATE TABLE blueprint_materials (blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER);
                INSERT INTO blueprint_products VALUES (687, 'manufacturing', 587, 1);
                INSERT INTO blueprint_materials VALUES (687, 'manufacturing', 34, 100);
                """;
            cmd.ExecuteNonQuery();
        }

        // Seed user.db with hangars, inventory, blueprints, bindings, and production_plans.
        using (var userConn = new SqliteConnection($"Data Source={paths.User}"))
        {
            userConn.Open();
            using var cmd = userConn.CreateCommand();
            cmd.CommandText =
                """
                CREATE TABLE hangars (id INTEGER PRIMARY KEY, name TEXT NOT NULL, solar_system_id INTEGER);
                CREATE TABLE inventory_items (id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER NOT NULL, type_id INTEGER NOT NULL, quantity INTEGER NOT NULL, cost_price REAL, created_at TEXT);
                CREATE TABLE user_blueprints (id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER NOT NULL, blueprint_type_id INTEGER NOT NULL, is_bpo INTEGER NOT NULL, me_level INTEGER NOT NULL DEFAULT 0, te_level INTEGER NOT NULL DEFAULT 0, runs INTEGER, quantity INTEGER NOT NULL DEFAULT 1, notes TEXT, cost_per_run REAL);
                CREATE TABLE plan_blueprint_bindings (plan_id INTEGER NOT NULL, blueprint_id INTEGER NOT NULL, runs_used INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (plan_id, blueprint_id));
                CREATE TABLE production_plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_type_id INTEGER NOT NULL,
                    blueprint_type_id INTEGER NOT NULL,
                    runs INTEGER NOT NULL DEFAULT 1,
                    parallels INTEGER NOT NULL DEFAULT 1,
                    me_level INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending',
                    started_at TEXT,
                    completed_at TEXT,
                    deposited INTEGER NOT NULL DEFAULT 0,
                    mat_hangar_id INTEGER NOT NULL DEFAULT 1,
                    deposit_hangar_id INTEGER NOT NULL DEFAULT 2,
                    assigned_blueprint_id INTEGER,
                    solar_system_id INTEGER,
                    material_short TEXT,
                    deducted_materials TEXT,
                    material_cost_snapshot TEXT,
                    activity TEXT DEFAULT 'manufacturing',
                    decryptor_type_id INTEGER,
                    actual_output_runs INTEGER,
                    bp_attempt_short INTEGER
                );
                INSERT INTO hangars (id, name) VALUES (1, '材料机库'), (2, '成品机库');
                INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at) VALUES (1, 34, 500, 5.0, '2026-01-01');
                INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity) VALUES (10, 1, 687, 0, 0, 0, 5, 1);
                INSERT INTO production_plans (id, product_type_id, blueprint_type_id, runs, parallels, me_level, status, mat_hangar_id, deposit_hangar_id, activity)
                VALUES (100, 587, 687, 2, 1, 0, 'pending', 1, 2, 'manufacturing');
                """;
            cmd.ExecuteNonQuery();
        }

        return new EveDatabase(paths);
    }

    [Fact]
    public void Start_deducts_materials_and_keeps_bound_blueprint()
    {
        using var db = CreateSeededDatabase();
        var cmd = new SqlitePlanExecutionCommand(db);

        var bind = cmd.BindBlueprint(100, 10, 2);
        Assert.True(bind.Ok, bind.Message);

        var start = cmd.Start(100);
        Assert.True(start.Ok, start.Message);
        Assert.Equal(PlanStatus.Running, start.StatusAfter);

        using var scope = db.AcquireReadOnly(DatabaseAlias.User);
        using var inv = scope.CreateCommand("SELECT quantity FROM user.inventory_items WHERE hangar_id = 1 AND type_id = 34");
        Assert.Equal(300L, Convert.ToInt64(inv.ExecuteScalar()));

        using var bnd = scope.CreateCommand("SELECT runs_used FROM user.plan_blueprint_bindings WHERE plan_id = 100 AND blueprint_id = 10");
        Assert.Equal(2L, Convert.ToInt64(bnd.ExecuteScalar()));
    }

    [Fact]
    public void Cancel_rolls_back_materials_and_releases_blueprint_binding()
    {
        using var db = CreateSeededDatabase();
        var cmd = new SqlitePlanExecutionCommand(db);

        Assert.True(cmd.BindBlueprint(100, 10, 2).Ok);
        Assert.True(cmd.Start(100).Ok);

        var cancel = cmd.Cancel(100);
        Assert.True(cancel.Ok, cancel.Message);
        Assert.Equal(PlanStatus.Pending, cancel.StatusAfter);

        using var scope = db.AcquireReadOnly(DatabaseAlias.User);
        using var inv = scope.CreateCommand("SELECT quantity FROM user.inventory_items WHERE hangar_id = 1 AND type_id = 34");
        Assert.Equal(500L, Convert.ToInt64(inv.ExecuteScalar()));

        using var bnd = scope.CreateCommand("SELECT COUNT(*) FROM user.plan_blueprint_bindings WHERE plan_id = 100");
        Assert.Equal(0L, Convert.ToInt64(bnd.ExecuteScalar()));
    }

    [Fact]
    public void Deliver_deposits_product_consumes_bpc_runs_and_releases_binding()
    {
        using var db = CreateSeededDatabase();
        var cmd = new SqlitePlanExecutionCommand(db);

        Assert.True(cmd.BindBlueprint(100, 10, 2).Ok);
        Assert.True(cmd.Start(100).Ok);
        Assert.True(cmd.Complete(100).Ok);

        var deliver = cmd.Deliver(100);
        Assert.True(deliver.Ok, deliver.Message);
        Assert.Equal(PlanStatus.Completed, deliver.StatusAfter);

        using var scope = db.AcquireReadOnly(DatabaseAlias.User);
        using var prod = scope.CreateCommand("SELECT quantity, cost_price FROM user.inventory_items WHERE hangar_id = 2 AND type_id = 587");
        using var reader = prod.ExecuteReader();
        Assert.True(reader.Read());
        Assert.Equal(2L, reader.GetInt64(0));
        Assert.Equal(500.0, reader.GetDouble(1), precision: 2);

        using var bp = scope.CreateCommand("SELECT runs FROM user.user_blueprints WHERE id = 10");
        Assert.Equal(3L, Convert.ToInt64(bp.ExecuteScalar()));

        using var bnd = scope.CreateCommand("SELECT COUNT(*) FROM user.plan_blueprint_bindings WHERE plan_id = 100");
        Assert.Equal(0L, Convert.ToInt64(bnd.ExecuteScalar()));
    }
}
