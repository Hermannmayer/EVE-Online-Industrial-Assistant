using Eve.Domain.Logistics;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Shortest jump search over the gate graph.</summary>
/// <remarks>
/// The security-filter case is the one that matters: a filter applied after the search
/// reports "unreachable" for pairs that are reachable the long way, which would make
/// high-sec courier contracts silently disappear from the list.
/// </remarks>
public sealed class GateGraphTests
{
    /// <summary>A short low-sec shortcut and a longer high-sec detour between 1 and 5.</summary>
    private static readonly Dictionary<int, IReadOnlyList<int>> Graph = new()
    {
        [1] = [2],
        [2] = [1, 3],
        [3] = [2, 4],
        [4] = [3, 5],
        [5] = [4, 6],
        [6] = [5],
    };

    private static readonly Dictionary<int, double> Security = new()
    {
        [1] = 0.9,
        [2] = 0.9,
        [3] = 0.2,
        [4] = 0.9,
        [5] = 0.9,
        [6] = 0.9,
    };

    [Fact]
    public void CountsHopsAlongAChain()
    {
        Assert.Equal(4, GateGraph.ShortestJumps(Graph, Security, 1, 5));
    }

    [Fact]
    public void SameSystemIsZeroJumps()
    {
        // Zero, not one: a contract inside one system covers no jumps, and reporting 1
        // would divide every reward-per-jump figure by the wrong number.
        Assert.Equal(0, GateGraph.ShortestJumps(Graph, Security, 3, 3, minSecurity: 0.9));
    }

    [Fact]
    public void SecurityFilterRemovesSystemsBeforeSearching()
    {
        // System 3 is the only way through at 0.9, so the route must come back unreachable.
        // A search-then-filter implementation would return 4 here and then reject it.
        Assert.Null(GateGraph.ShortestJumps(Graph, Security, 1, 5, minSecurity: 0.9));
    }

    [Fact]
    public void LowSecurityThresholdKeepsTheShortRoute()
    {
        Assert.Equal(4, GateGraph.ShortestJumps(Graph, Security, 1, 5, minSecurity: 0.0));
    }

    [Fact]
    public void EndSystemBelowThresholdIsUnreachable()
    {
        // 3 itself is excluded, so even a one-jump trip to it must fail.
        Assert.Null(GateGraph.ShortestJumps(Graph, Security, 2, 3, minSecurity: 0.5));
    }

    [Fact]
    public void UnknownSystemIsNotSameSystem()
    {
        // Null, not 0: "no route" and "same place" are different answers.
        Assert.Null(GateGraph.ShortestJumps(Graph, Security, 1, 999));
        Assert.Null(GateGraph.ShortestJumps(Graph, Security, 999, 1));
    }

    [Fact]
    public void UnknownSecurityCountsAsAllowed()
    {
        // The gate and security tables can disagree; refusing on a gap would make routes vanish.
        var noSecurity = new Dictionary<int, double>();
        Assert.Equal(4, GateGraph.ShortestJumps(Graph, noSecurity, 1, 5, minSecurity: 0.9));
    }
}