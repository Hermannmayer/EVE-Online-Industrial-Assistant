using Eve.Domain.Industry;
using Eve.Infrastructure.Commands;
using Eve.Infrastructure.Data;
using Eve.Infrastructure.Schema;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Logging.Abstractions;
using Xunit;

namespace Eve.Infrastructure.Tests.Commands;

/// <summary>CRUD and JSON rig serialization tests for <see cref="SqliteHangarConfigRepository"/>.</summary>
public sealed class SqliteHangarConfigRepositoryTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "eve-hangar-" + Guid.NewGuid().ToString("N"));

    /// <summary>Creates the temp directory.</summary>
    public SqliteHangarConfigRepositoryTests() => Directory.CreateDirectory(_dir);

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
    public async Task Crud_and_rigs_json_roundtrip_work()
    {
        var ct = TestContext.Current.CancellationToken;
        var paths = new EveDatabasePaths(
            Path.Combine(_dir, "reference.db"),
            Path.Combine(_dir, "market.db"),
            Path.Combine(_dir, "user.db"),
            Path.Combine(_dir, "blueprint.db"));
        using var db = new EveDatabase(paths);
        await new SqliteSchemaInitializer(db, NullLogger<SqliteSchemaInitializer>.Instance).EnsureInitializedAsync(ct);

        var repo = new SqliteHangarConfigRepository(db);

        var id = await repo.CreateAsync("索迪约工厂", "主制造基地", 30000142, "sotiyo", 0.01, ["37160", "37162"], ct);
        Assert.True(id > 1);

        var loaded = await repo.GetByIdAsync(id, ct);
        Assert.NotNull(loaded);
        Assert.Equal("索迪约工厂", loaded.Name);
        Assert.Equal("主制造基地", loaded.Notes);
        Assert.Equal(30000142, loaded.SolarSystemId);
        Assert.Equal("sotiyo", loaded.FacilityType);
        Assert.Equal(0.01, loaded.FacilityTax);
        Assert.Equal(["37160", "37162"], loaded.Rigs);

        var updated = loaded with { FacilityTax = 0.02, Rigs = ["37160"] };
        await repo.UpdateAsync(updated, ct);

        var all = await repo.ListAllAsync(ct);
        Assert.Equal(2, all.Count);
        var reloaded = all.Single(h => h.Id == id);
        Assert.Equal(0.02, reloaded.FacilityTax);
        Assert.Equal(["37160"], reloaded.Rigs);

        await repo.DeleteAsync(id, ct);
        Assert.Null(await repo.GetByIdAsync(id, ct));
    }
}
