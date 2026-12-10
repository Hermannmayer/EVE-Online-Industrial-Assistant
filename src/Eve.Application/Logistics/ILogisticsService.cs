namespace Eve.Application.Logistics;

/// <summary>Shortest route between two solar systems.</summary>
/// <param name="Jumps">Jump count, or null when no allowed route exists.</param>
/// <param name="MinSecurity">Lowest security status among the endpoints; null when unknown.</param>
/// <remarks>
/// <see cref="Jumps"/> is null rather than 0 for "no route": the courier column divides
/// the reward by the jump count, so a 0 would either divide by zero or claim the contract
/// needs no travel.
/// </remarks>
public sealed record RouteResult(int? Jumps, double? MinSecurity)
{
    /// <summary>Whether any route exists.</summary>
    public bool IsReachable => Jumps is not null;
}

/// <summary>Jump distances between solar systems.</summary>
/// <remarks>
/// Needed by courier contracts: a reward only means something divided by the jumps.
/// v1's <c>services/logistics.py</c> does the same job over the same graph.
/// </remarks>
public interface ILogisticsService
{
    /// <summary>Compute the shortest route.</summary>
    /// <param name="fromSystemId">Start system.</param>
    /// <param name="toSystemId">End system.</param>
    /// <param name="minSecurity">Lowest security a system may have and still be used.</param>
    /// <returns>The route; never null.</returns>
    /// <remarks>Side effect: the first call loads the gate graph from the SDE database.</remarks>
    RouteResult ComputeRoute(int fromSystemId, int toSystemId, double minSecurity = 0.0);
}