using Eve.Infrastructure.Data;
using Eve.Infrastructure.Schema;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Logging.Abstractions;
using Xunit;

namespace Eve.Infrastructure.Tests.Schema;

/// <summary>Schema initialiser: empty database creation and idempotency.</summary>
public sealed class SqliteSchemaInitializerTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "eve-schema-" + Guid.NewGuid().ToString("N"));

    /// <summary>Creates the temp directory.</summary>
    public SqliteSchemaInitializerTests() => Directory.CreateDirectory(_dir);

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

    [Fact]
    public async Task Empty_databases_get_tables_and_default_hangar_across_all_four_dbs()
    {
        var paths = new EveDatabasePaths(
            Path.Combine(_dir, "reference.db"),
            Path.Combine(_dir, "market.db"),
            Path.Combine(_dir, "user.db"),
            Path.Combine(_dir, "blueprint.db"));
        using var db = new EveDatabase(paths);
        var initializer = new SqliteSchemaInitializer(db, NullLogger<SqliteSchemaInitializer>.Instance);

        await initializer.EnsureInitializedAsync(TestContext.Current.CancellationToken);
        await initializer.EnsureInitializedAsync(TestContext.Current.CancellationToken);

        Assert.True(File.Exists(paths.Ref));
        Assert.True(File.Exists(paths.Market));
        Assert.True(File.Exists(paths.User));
        Assert.True(File.Exists(paths.Blueprint));

        using var scope = db.AcquireReadOnly(DatabaseAlias.User, DatabaseAlias.Market, DatabaseAlias.Ref, DatabaseAlias.Blueprint);
        using var count = scope.CreateCommand("SELECT COUNT(*), MIN(name) FROM user.hangars");
        using var reader = count.ExecuteReader();
        Assert.True(reader.Read());
        Assert.Equal(1, reader.GetInt32(0));
        Assert.Equal("默认机库", reader.GetString(1));

        using var refCmd = scope.CreateCommand("SELECT COUNT(*) FROM ref.item");
        Assert.Equal(0L, refCmd.ExecuteScalar());

        using var mktCmd = scope.CreateCommand("SELECT COUNT(*) FROM mkt.market_prices");
        Assert.Equal(0L, mktCmd.ExecuteScalar());

        using var bpCmd = scope.CreateCommand("SELECT COUNT(*) FROM bp.blueprint_activities");
        Assert.Equal(0L, bpCmd.ExecuteScalar());
    }
}
