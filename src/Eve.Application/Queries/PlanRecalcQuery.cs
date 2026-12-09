using Eve.Domain.Plans;

namespace Eve.Application.Queries;

/// <summary>Result of recalculating one plan's derived fields.</summary>
/// <param name="PlanId">Plan id.</param>
/// <param name="Ok">Whether the recalculation produced usable numbers.</param>
/// <param name="Reason">Why it failed; null on success.</param>
/// <param name="Totals">Totals; null when <paramref name="Ok"/> is false.</param>
public sealed record PlanRecalcResult(
    long PlanId,
    bool Ok,
    string? Reason,
    PlanTotals? Totals);

/// <summary>Recalculates a plan's derived columns from its recipe and live prices.</summary>
/// <remarks>
/// <para>
/// Needed because the plan table's profit / margin / isk-per-hour columns are stored
/// values written by v1. Editing runs or ME without recomputing them leaves the row
/// self-contradictory -- "runs doubled but profit unchanged" -- and the user has no
/// way to tell which number is stale.
/// </para>
/// <para>
/// The arithmetic is <see cref="PlanMetrics.CalculateTotals"/>, which mirrors v1's
/// <c>plan_metrics.py</c>; this type only gathers inputs.
/// </para>
/// </remarks>
public interface IPlanRecalcQuery
{
    /// <summary>Recalculate one plan.</summary>
    /// <param name="planId">Plan id.</param>
    /// <param name="regionId">Region for material and product prices.</param>
    /// <param name="runsOverride">Runs to use instead of the stored value; null keeps it.</param>
    /// <param name="parallelsOverride">Parallels to use instead of the stored value; null keeps it.</param>
    /// <param name="meOverride">ME to use instead of the stored value; null keeps it.</param>
    /// <returns>Totals, or a reason why they could not be produced.</returns>
    /// <remarks>
    /// Returns a reason rather than throwing when the recipe or prices are missing:
    /// a single plan with no blueprint must not abort a batch refresh.
    /// </remarks>
    PlanRecalcResult Recalculate(
        long planId,
        int regionId = 10000002,
        int? runsOverride = null,
        int? parallelsOverride = null,
        int? meOverride = null);
}