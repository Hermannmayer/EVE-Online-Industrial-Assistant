using Eve.Application.Queries;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>BFS shortest-path router over <c>ref.solar_system</c> and <c>ref.stargate</c>.</summary>
/// <param name="database">Connection factory.</param>
public sealed class SqliteSystemJumpRouter(EveDatabase database) : ISystemJumpRouter
{
    private const double HighSecThreshold = 0.45;

    private readonly object _gate = new();
    private Dictionary<int, List<int>>? _adjacency;
    private Dictionary<int, double>? _security;

    /// <inheritdoc />
    public Task<JumpRouteResult> ComputeHighSecRouteAsync(int? fromSystemId, int? toSystemId, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();

        if (fromSystemId is not > 0 || toSystemId is not > 0)
        {
            return Task.FromResult(new JumpRouteResult(JumpRouteState.UnknownLocation, null, "未知地点"));
        }

        var (adjacency, security) = EnsureGraphLoaded();
        var start = fromSystemId.Value;
        var goal = toSystemId.Value;

        if (!security.TryGetValue(start, out var startSec) || !security.TryGetValue(goal, out var goalSec))
        {
            return Task.FromResult(new JumpRouteResult(JumpRouteState.UnknownLocation, null, "未知地点"));
        }

        if (startSec < HighSecThreshold || goalSec < HighSecThreshold)
        {
            return Task.FromResult(new JumpRouteResult(JumpRouteState.RequiresLowSec, null, "需穿低安"));
        }

        if (start == goal)
        {
            return Task.FromResult(new JumpRouteResult(JumpRouteState.HighSecReachable, 0, "0 跳"));
        }

        var visited = new HashSet<int> { start };
        var queue = new Queue<(int SystemId, int Jumps)>();
        queue.Enqueue((start, 0));

        while (queue.Count > 0)
        {
            ct.ThrowIfCancellationRequested();
            var (current, jumps) = queue.Dequeue();

            if (!adjacency.TryGetValue(current, out var neighbors))
            {
                continue;
            }

            foreach (var next in neighbors)
            {
                if (!visited.Add(next))
                {
                    continue;
                }

                if (!security.TryGetValue(next, out var sec) || sec < HighSecThreshold)
                {
                    continue;
                }

                var nextJumps = jumps + 1;
                if (next == goal)
                {
                    return Task.FromResult(new JumpRouteResult(JumpRouteState.HighSecReachable, nextJumps, $"{nextJumps} 跳"));
                }

                queue.Enqueue((next, nextJumps));
            }
        }

        return Task.FromResult(new JumpRouteResult(JumpRouteState.RequiresLowSec, null, "需穿低安"));
    }

    private (Dictionary<int, List<int>> Adjacency, Dictionary<int, double> Security) EnsureGraphLoaded()
    {
        lock (_gate)
        {
            if (_adjacency is not null && _security is not null)
            {
                return (_adjacency, _security);
            }

            var security = new Dictionary<int, double>();
            var adjacency = new Dictionary<int, List<int>>();

            using var scope = database.AcquireReadOnly(DatabaseAlias.Ref);

            using (var sysCmd = scope.CreateCommand("SELECT solar_system_id, security FROM ref.solar_system"))
            using (var reader = sysCmd.ExecuteReader())
            {
                while (reader.Read())
                {
                    security[reader.GetInt32(0)] = reader.GetDouble(1);
                }
            }

            using (var gateCmd = scope.CreateCommand(
                "SELECT a.solar_system_id, b.solar_system_id " +
                "FROM ref.stargate a JOIN ref.stargate b ON b.stargate_id = a.destination_system_id"))
            using (var reader = gateCmd.ExecuteReader())
            {
                while (reader.Read())
                {
                    var from = reader.GetInt32(0);
                    var to = reader.GetInt32(1);
                    if (!adjacency.TryGetValue(from, out var list))
                    {
                        list = [];
                        adjacency[from] = list;
                    }

                    list.Add(to);
                }
            }

            _security = security;
            _adjacency = adjacency;
            return (adjacency, security);
        }
    }
}
