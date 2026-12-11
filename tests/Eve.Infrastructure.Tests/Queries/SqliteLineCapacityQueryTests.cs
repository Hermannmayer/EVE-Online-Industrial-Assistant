using Eve.Infrastructure.Data;
using Eve.Infrastructure.Queries;
using Eve.Infrastructure.Schema;
using Eve.Infrastructure.Skills;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Logging.Abstractions;
using Xunit;

namespace Eve.Infrastructure.Tests.Queries;

/// <summary>Slot limit and active usage tests for <see cref="SqliteLineCapacityQuery"/>.</summary>
public sealed class SqliteLineCapacityQueryTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "eve-cap-" + Guid.NewGuid().ToString("N"));

    /// <summary>Creates the temp directory.</summary>
    public SqliteLineCapacityQueryTests() => Directory.CreateDirectory(_dir);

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
    public async Task Computes_skill_limits_and_counts_active_plans()
    {
        var ct = TestContext.Current.CancellationToken;
        var paths = new EveDatabasePaths(
            Path.Combine(_dir, "reference.db"),
            Path.Combine(_dir, "market.db"),
            Path.Combine(_dir, "user.db"),
            Path.Combine(_dir, "blueprint.db"));
        using var db = new EveDatabase(paths);
        await new SqliteSchemaInitializer(db, NullLogger<SqliteSchemaInitializer>.Instance).EnsureInitializedAsync(ct);

        using (var conn = new SqliteConnection($"Data Source={paths.User}"))
        {
            conn.Open();
            using var cmd = conn.CreateCommand();
            cmd.CommandText =
                """
                ALTER TABLE production_plans ADD COLUMN status TEXT;
                INSERT INTO production_plans (char_name, activity, status) VALUES
                    ('PilotA', 'manufacturing', 'running'),
                    ('PilotA', 'manufacturing', 'ready'),
                    ('PilotA', 'invention', 'running'),
                    ('PilotA', 'reaction', 'in_progress'),
                    ('PilotA', 'manufacturing', 'completed');
                """;
            cmd.ExecuteNonQuery();
        }

        var charConfigPath = Path.Combine(_dir, "char_config.json");
        await File.WriteAllTextAsync(
            charConfigPath,
            """
            {
              "current": "PilotA",
              "characters": {
                "PilotA": {
                  "skills": {
                    "Mass Production": 5,
                    "Advanced Mass Production": 4,
                    "Laboratory Operation": 5,
                    "Reactions": 3
                  }
                }
              }
            }
            """,
            ct);

        var query = new SqliteLineCapacityQuery(db, new CharConfigReader(charConfigPath));
        var rows = await query.GetAllAsync(ct);

        var pilot = Assert.Single(rows);
        Assert.Equal("PilotA", pilot.CharacterName);
        Assert.Equal(2, pilot.ManufacturingUsed);
        Assert.Equal(10, pilot.ManufacturingMax);
        Assert.Equal(1, pilot.ScienceUsed);
        Assert.Equal(6, pilot.ScienceMax);
        Assert.Equal(1, pilot.ReactionUsed);
        Assert.Equal(4, pilot.ReactionMax);
    }
}
