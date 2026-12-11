using Eve.Application.Schema;
using Eve.Infrastructure.Data;
using Eve.Infrastructure.Schema;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Logging.Abstractions;
using Xunit;

namespace Eve.Infrastructure.Tests.Schema;

public sealed class DatabaseReadinessTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "eve-ready-" + Guid.NewGuid().ToString("N"));

    public DatabaseReadinessTests() => Directory.CreateDirectory(_dir);

    public void Dispose()
    {
        SqliteConnection.ClearAllPools();
        try
        {
            Directory.Delete(_dir, recursive: true);
        }
        catch (IOException)
        {
        }
    }

    [Fact]
    public async Task Empty_initialized_databases_fail_readiness_gates()
    {
        var paths = new EveDatabasePaths(
            Path.Combine(_dir, "reference.db"),
            Path.Combine(_dir, "market.db"),
            Path.Combine(_dir, "user.db"),
            Path.Combine(_dir, "blueprint.db"));
        using var db = new EveDatabase(paths);
        var initializer = new SqliteSchemaInitializer(db, NullLogger<SqliteSchemaInitializer>.Instance);
        await initializer.EnsureInitializedAsync(TestContext.Current.CancellationToken);

        var readiness = DatabaseReadiness.InspectContent(paths);
        Assert.True(readiness.AllFilesPresent);
        Assert.False(readiness.IsReady);
        Assert.Equal(0, readiness.NamedItemsCount);
        Assert.Equal(1.0, readiness.MissingNameRatio);
        Assert.Equal(0, readiness.MarketPricesCount);
        Assert.Equal(0, readiness.BlueprintActivitiesCount);
        Assert.Equal(0, readiness.SolarSystemsCount);
        Assert.Equal(0, readiness.MarketGroupsCount);
    }

    [Fact]
    public void Readiness_gate_passes_only_when_all_six_thresholds_are_met()
    {
        var ready = new BootstrapReadiness(
            NamedItemsCount: 50_000,
            MissingNameRatio: 0.02,
            MarketPricesCount: 1,
            BlueprintActivitiesCount: 1_001,
            AllFilesPresent: true,
            MissingAliases: [],
            SolarSystemsCount: 1,
            MarketGroupsCount: 1);
        Assert.True(ready.IsReady);

        Assert.False((ready with { NamedItemsCount = 49_999 }).IsReady);
        Assert.False((ready with { MissingNameRatio = 0.05 }).IsReady);
        Assert.False((ready with { MarketPricesCount = 0 }).IsReady);
        Assert.False((ready with { BlueprintActivitiesCount = 1_000 }).IsReady);
        Assert.False((ready with { AllFilesPresent = false }).IsReady);
        Assert.False((ready with { SolarSystemsCount = 0 }).IsReady);
        Assert.False((ready with { MarketGroupsCount = 0 }).IsReady);
    }
}
