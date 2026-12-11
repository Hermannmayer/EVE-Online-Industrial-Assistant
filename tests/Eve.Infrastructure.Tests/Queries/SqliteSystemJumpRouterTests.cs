using Eve.Application.Queries;
using Eve.Infrastructure.Data;
using Eve.Infrastructure.Queries;
using Microsoft.Data.Sqlite;
using Xunit;

namespace Eve.Infrastructure.Tests.Queries;

/// <summary>BFS high-sec routing tests for <see cref="SqliteSystemJumpRouter"/>.</summary>
public sealed class SqliteSystemJumpRouterTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "eve-router-" + Guid.NewGuid().ToString("N"));

    /// <summary>Creates the temp directory.</summary>
    public SqliteSystemJumpRouterTests() => Directory.CreateDirectory(_dir);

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

    private EveDatabase CreateSeededRefDb()
    {
        var paths = new EveDatabasePaths(
            Path.Combine(_dir, "reference.db"),
            Path.Combine(_dir, "market.db"),
            Path.Combine(_dir, "user.db"),
            Path.Combine(_dir, "blueprint.db"));

        using var conn = new SqliteConnection($"Data Source={paths.Ref}");
        conn.Open();
        using var cmd = conn.CreateCommand();
        cmd.CommandText =
            """
            CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, security REAL NOT NULL);
            CREATE TABLE stargate (stargate_id INTEGER PRIMARY KEY, solar_system_id INTEGER NOT NULL, destination_system_id INTEGER NOT NULL);

            -- 1 (0.9) -- 2 (0.6) -- 3 (0.5)
            -- 2 (0.6) -- 4 (0.3 lowsec) -- 5 (0.8 isolated highsec)
            INSERT INTO solar_system VALUES (1, 0.9), (2, 0.6), (3, 0.5), (4, 0.3), (5, 0.8);

            INSERT INTO stargate VALUES (101, 1, 201), (201, 2, 101);
            INSERT INTO stargate VALUES (202, 2, 301), (301, 3, 202);
            INSERT INTO stargate VALUES (203, 2, 401), (401, 4, 203);
            INSERT INTO stargate VALUES (402, 4, 501), (501, 5, 402);
            """;
        cmd.ExecuteNonQuery();

        return new EveDatabase(paths);
    }

    [Fact]
    public async Task Highsec_route_returns_shortest_jumps_and_avoids_lowsec()
    {
        var ct = TestContext.Current.CancellationToken;
        using var db = CreateSeededRefDb();
        var router = new SqliteSystemJumpRouter(db);

        var unknown = await router.ComputeHighSecRouteAsync(null, 3, ct);
        Assert.Equal(JumpRouteState.UnknownLocation, unknown.State);
        Assert.Equal("未知地点", unknown.DisplayText);

        var reachable = await router.ComputeHighSecRouteAsync(1, 3, ct);
        Assert.Equal(JumpRouteState.HighSecReachable, reachable.State);
        Assert.Equal(2, reachable.Jumps);
        Assert.Equal("2 跳", reachable.DisplayText);

        var lowsec = await router.ComputeHighSecRouteAsync(1, 5, ct);
        Assert.Equal(JumpRouteState.RequiresLowSec, lowsec.State);
        Assert.Null(lowsec.Jumps);
        Assert.Equal("需穿低安", lowsec.DisplayText);
    }
}
