namespace Eve.Application.Queries;

/// <summary>Price of one item at one trade hub.</summary>
/// <param name="HubName">Hub display name, e.g. Jita.</param>
/// <param name="RegionId">Region the hub belongs to.</param>
/// <param name="BuyPrice">Highest buy order; null when there is no bid.</param>
/// <param name="SellPrice">Lowest sell order; null when nothing is listed.</param>
/// <param name="SellPriceReliable">Whether the sell price has enough depth to trust.</param>
public sealed record HubPriceRow(
    string HubName,
    int RegionId,
    double? BuyPrice,
    double? SellPrice,
    bool? SellPriceReliable);

/// <summary>Cross-hub price comparison for one item.</summary>
/// <param name="TypeId">Item type id.</param>
/// <param name="Hubs">One row per hub, in the order the hubs are configured.</param>
public sealed record HubPriceComparison(int TypeId, IReadOnlyList<HubPriceRow> Hubs);

/// <summary>Compares one item's price across the trade hubs.</summary>
/// <remarks>
/// <para>
/// This is the panel that answers "where should I buy this": a price in the hub you are
/// standing in says nothing about whether hauling it somewhere else pays.
/// </para>
/// <para>
/// Hubs are read from configuration rather than hardcoded here. A hub with no price row
/// still gets an entry with nulls -- omitting it would make a missing market look like a
/// market that does not exist.
/// </para>
/// </remarks>
public interface IHubPriceQuery
{
    /// <summary>Read this item's price at every configured hub.</summary>
    /// <param name="typeId">Item type id.</param>
    /// <returns>One row per hub; empty when the type id is unknown.</returns>
    /// <remarks>Pure query, no side effects.</remarks>
    HubPriceComparison Compare(int typeId);
}