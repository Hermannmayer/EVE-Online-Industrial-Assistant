namespace Eve.Application.Queries;

/// <summary>Outcome state of a high-sec jump route calculation.</summary>
public enum JumpRouteState
{
    /// <summary>Not yet computed.</summary>
    Uncomputed,

    /// <summary>Start or destination location is unknown.</summary>
    UnknownLocation,

    /// <summary>No pure high-sec route exists (requires low/null-sec).</summary>
    RequiresLowSec,

    /// <summary>Reachable through high-sec stargates.</summary>
    HighSecReachable,
}

/// <summary>Result of a high-sec jump route lookup.</summary>
/// <param name="State">Route state.</param>
/// <param name="Jumps">Number of stargate jumps when reachable, otherwise null.</param>
/// <param name="DisplayText">Localized 4-state display text.</param>
public sealed record JumpRouteResult(JumpRouteState State, int? Jumps, string DisplayText);

/// <summary>Computes shortest high-security stargate routes between solar systems.</summary>
public interface ISystemJumpRouter
{
    /// <summary>Compute the shortest high-security (<c>security &gt;= 0.45</c>) route between two systems.</summary>
    /// <param name="fromSystemId">Origin solar system id.</param>
    /// <param name="toSystemId">Destination solar system id.</param>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>Route state, jump count, and 4-state display text.</returns>
    Task<JumpRouteResult> ComputeHighSecRouteAsync(int? fromSystemId, int? toSystemId, CancellationToken ct = default);
}
