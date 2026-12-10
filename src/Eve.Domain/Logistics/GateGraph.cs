namespace Eve.Domain.Logistics;

/// <summary>Shortest jump count over the stargate graph.</summary>
/// <remarks>
/// <para>
/// A plain breadth-first search: every gate is one jump, so an unweighted BFS is exact.
/// </para>
/// <para>
/// The security filter removes systems below a threshold <b>before</b> searching, rather
/// than rejecting a finished route. Filtering afterwards would find the short low-sec
/// route and then discard it, reporting "unreachable" for a pair that is perfectly
/// reachable the long way round.
/// </para>
/// </remarks>
public static class GateGraph
{
    /// <summary>Jumps between two systems, or null when no allowed route exists.</summary>
    /// <param name="adjacency">System id to neighbouring system ids.</param>
    /// <param name="security">System id to security status; unknown systems are treated as allowed.</param>
    /// <param name="from">Start system.</param>
    /// <param name="to">End system.</param>
    /// <param name="minSecurity">Lowest security a system may have and still be used.</param>
    /// <returns>Jump count; 0 when both ends are the same system; null when unreachable.</returns>
    /// <remarks>
    /// <para>
    /// Sameness returns 0 rather than 1: a contract between two stations in one system is
    /// zero jumps, and reporting 1 would inflate every reward-per-jump figure.
    /// </para>
    /// <para>
    /// An unknown start or end system returns null. Returning 0 would silently mean
    /// "same system", which is a different and wrong answer.
    /// </para>
    /// </remarks>
    public static int? ShortestJumps(
        IReadOnlyDictionary<int, IReadOnlyList<int>> adjacency,
        IReadOnlyDictionary<int, double> security,
        int from,
        int to,
        double minSecurity = 0.0)
    {
        ArgumentNullException.ThrowIfNull(adjacency);
        ArgumentNullException.ThrowIfNull(security);

        if (from == to)
        {
            return 0;
        }

        if (!Allowed(security, from, minSecurity) || !Allowed(security, to, minSecurity))
        {
            return null;
        }

        var visited = new HashSet<int> { from };
        var frontier = new Queue<int>();
        var distance = new Dictionary<int, int> { [from] = 0 };
        frontier.Enqueue(from);

        while (frontier.Count > 0)
        {
            var current = frontier.Dequeue();
            if (!adjacency.TryGetValue(current, out var neighbours))
            {
                continue;
            }

            foreach (var next in neighbours)
            {
                if (visited.Contains(next) || !Allowed(security, next, minSecurity))
                {
                    continue;
                }

                var steps = distance[current] + 1;
                if (next == to)
                {
                    return steps;
                }

                visited.Add(next);
                distance[next] = steps;
                frontier.Enqueue(next);
            }
        }

        return null;
    }

    /// <summary>Whether a system may be used at this security threshold.</summary>
    /// <remarks>Unknown systems are allowed: the security table and the gate table can disagree, and refusing on a gap would make routes vanish.</remarks>
    private static bool Allowed(IReadOnlyDictionary<int, double> security, int systemId, double minSecurity)
        => minSecurity <= 0.0 || !security.TryGetValue(systemId, out var value) || value >= minSecurity;
}