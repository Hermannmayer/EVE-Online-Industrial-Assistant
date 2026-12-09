namespace Eve.Application.Queries;

/// <summary>How far a stored plan profit has drifted from what today's prices support.</summary>
/// <param name="PlanId">Plan id.</param>
/// <param name="ProductName">Product display name.</param>
/// <param name="StoredProfit">Profit stored when the plan was last calculated.</param>
/// <param name="CurrentProfit">Profit implied by today's sell price and stored material cost.</param>
/// <param name="DriftPercent">Relative change from stored to current, in percent.</param>
/// <param name="StoredPrice">Sell price implied by the stored numbers.</param>
/// <param name="CurrentPrice">Sell price today; null when the item has no current quote.</param>
/// <param name="CreatedAt">When the plan was created.</param>
public sealed record StalePlanProfit(
    long PlanId,
    string ProductName,
    double StoredProfit,
    double? CurrentProfit,
    double? DriftPercent,
    double? StoredPrice,
    double? CurrentPrice,
    string? CreatedAt,
    string? Reason = null);

/// <summary>Finds plans whose stored profit no longer matches current market prices.</summary>
/// <remarks>
/// <para>
/// The stored profit / margin columns are a snapshot taken when the plan was last
/// calculated. They are never refreshed, so a plan written months ago can still claim a
/// large profit after the product's price has collapsed. Measured on this machine:
/// plan 460 showed a 302,000,000 ISK profit while today's price implied a 20,000,000 ISK
/// loss.
/// </para>
/// <para>
/// **This type only reads.** It deliberately does not rewrite the stored values:
/// overwriting them would destroy the record of what the user actually decided on, and
/// it would make the two numbers impossible to compare afterwards.
/// </para>
/// </remarks>
public interface IStalePlanProfitQuery
{
    /// <summary>Compare every plan's stored profit against today's prices.</summary>
    /// <param name="regionId">Region for the current sell price.</param>
    /// <param name="minDriftPercent">Only return plans drifting at least this far (default 20).</param>
    /// <returns>Drifted plans, largest absolute drift first.</returns>
    /// <remarks>Read-only, no side effects.</remarks>
    IReadOnlyList<StalePlanProfit> ListDrifted(int regionId = 10000002, double minDriftPercent = 20);
}