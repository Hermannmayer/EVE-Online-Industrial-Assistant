namespace Eve.Application.Queries;

/// <summary>One of the character's own market orders.</summary>
/// <param name="OrderId">ESI order id.</param>
/// <param name="IsBuy">True for a buy order, false for a sell order.</param>
/// <param name="Price">Unit price.</param>
/// <param name="VolumeTotal">Quantity placed.</param>
/// <param name="VolumeRemain">Quantity still unfilled.</param>
/// <param name="LocationName">Station or structure name.</param>
/// <param name="TypeId">Item type id.</param>
/// <param name="TypeName">Item name.</param>
/// <param name="IsCorp">True when the order belongs to the corporation.</param>
/// <param name="RemainingPercent">Share of the order still unfilled, 0-100.</param>
public sealed record OpenOrderRow(
    long OrderId,
    bool IsBuy,
    double Price,
    long VolumeTotal,
    long VolumeRemain,
    string? LocationName,
    int TypeId,
    string? TypeName,
    bool IsCorp)
{
    /// <summary>Share of the order still unfilled.</summary>
    public double RemainingPercent => VolumeTotal > 0 ? VolumeRemain * 100.0 / VolumeTotal : 0;

    /// <summary>Value still tied up in this order.</summary>
    public double RemainingValue => Price * VolumeRemain;
}

/// <summary>Reads the character's own open orders.</summary>
/// <remarks>
/// v1's dashboard shows these next to the item lookup, because "how much of my ISK is sitting
/// in unfilled orders" is context for every trade decision. The data is local (refreshed by
/// the order import); nothing here talks to ESI.
/// </remarks>
public interface IOpenOrderQuery
{
    /// <summary>Read every open order.</summary>
    /// <returns>Orders sorted by remaining value, largest first.</returns>
    /// <remarks>Pure query, no side effects.</remarks>
    IReadOnlyList<OpenOrderRow> ListAll();
}