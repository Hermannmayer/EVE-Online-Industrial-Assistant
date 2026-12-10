using Eve.Application.Logistics;
using Eve.Domain.Logistics;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Logistics;

/// <summary>Jump distances from the SDE stargate table.</summary>
/// <remarks>
/// <para>
/// <c>stargate.destination_system_id</c> is **misnamed**: verified against this machine's
/// reference.db, all 13,776 values fall in the stargate id range (50,000,001-50,016,569)
/// and none in the system id range. It holds the destination *gate*, so each edge comes
/// from joining <c>stargate</c> to itself.
/// </para>
/// <para>
/// The graph is built once and kept: 13,776 rows, a couple of megabytes at most, and
/// rebuilding it per contract row would dominate the query time.
/// </para>
/// </remarks>
public sealed class SqliteLogisticsService : ILogisticsService
{
    /// <summary>Self-join that turns destination gate ids into destination system ids.</summary>
    private const string EdgeSql =
        "SELECT a.solar_system_id, b.solar_system_id " +
        "FROM stargate a JOIN stargate b ON b.stargate_id = a.destination_system_id";

    private readonly EveDatabase _database;
    private readonly Lock _gate = new();

    private Dictionary<int, IReadOnlyList<int>>? _adjacency;
    private Dictionary<int, double>? _security;

    /// <summary>Create the service.</summary>
    /// <param name="database">Database gateway.</param>
    public SqliteLogisticsService(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public RouteResult ComputeRoute(int fromSystemId, int toSystemId, double minSecurity = 0.0)
    {
        var (adjacency, security) = Load();

        var jumps = GateGraph.ShortestJumps(adjacency, security, fromSystemId, toSystemId, minSecurity);
        if (jumps is null)
        {
            return new RouteResult(null, null);
        }

        return new RouteResult(jumps, MinEndpointSecurity(security, fromSystemId, toSystemId));
    }

    /// <summary>Lowest security among the two endpoints.</summary>
    /// <remarks>
    /// Endpoints only: the search does not record the path. The courier view shows this as
    /// context; the jump count is what it divides by.
    /// </remarks>
    private static double? MinEndpointSecurity(
        IReadOnlyDictionary<int, double> security,
        int from,
        int to)
    {
        var values = new List<double>();
        if (security.TryGetValue(from, out var start))
        {
            values.Add(start);
        }

        if (security.TryGetValue(to, out var end))
        {
            values.Add(end);
        }

        return values.Count == 0 ? null : values.Min();
    }

    private (Dictionary<int, IReadOnlyList<int>> Adjacency, Dictionary<int, double> Security) Load()
    {
        lock (_gate)
        {
            if (_adjacency is not null && _security is not null)
            {
                return (_adjacency, _security);
            }

            var adjacency = new Dictionary<int, List<int>>();
            var security = new Dictionary<int, double>();

            try
            {
                using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);

                using (var edges = scope.CreateCommand(EdgeSql))
                using (var reader = edges.ExecuteReader())
                {
                    while (reader.Read())
                    {
                        var a = reader.GetInt32(0);
                        var b = reader.GetInt32(1);

                        if (!adjacency.TryGetValue(a, out var list))
                        {
                            adjacency[a] = list = [];
                        }

                        list.Add(b);
                    }
                }

                using (var systems = scope.CreateCommand("SELECT solar_system_id, security FROM solar_system"))
                using (var reader = systems.ExecuteReader())
                {
                    while (reader.Read())
                    {
                        if (!reader.IsDBNull(1))
                        {
                            security[reader.GetInt32(0)] = reader.GetDouble(1);
                        }
                    }
                }
            }
            catch (SqliteException)
            {
                // Without the SDE every route is unreachable; returning empty maps keeps the
                // contract page working, just without jump counts.
            }

            _adjacency = adjacency.ToDictionary(entry => entry.Key, entry => (IReadOnlyList<int>)entry.Value);
            _security = security;
            return (_adjacency, _security);
        }
    }
}