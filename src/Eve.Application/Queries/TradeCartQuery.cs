namespace Eve.Application.Queries;

/// <summary>One line of the trade cart.</summary>
/// <param name="TypeId">Item type id.</param>
/// <param name="Name">Display name.</param>
/// <param name="FromHub">Source hub.</param>
/// <param name="FromMode">Price side at the source (sell/buy).</param>
/// <param name="ToHub">Destination hub.</param>
/// <param name="ToMode">Price side at the destination.</param>
/// <param name="PriceA">Source unit price.</param>
/// <param name="PriceB">Destination unit price.</param>
/// <param name="Spread">Unit spread = PriceB - PriceA.</param>
/// <param name="Volume">Unit volume (m3).</param>
/// <param name="Quantity">Quantity to move.</param>
/// <param name="Purchased">Whether this line was marked as bought.</param>
public sealed record CartLine(
    int TypeId,
    string Name,
    string FromHub,
    string FromMode,
    string ToHub,
    string ToMode,
    double PriceA,
    double PriceB,
    double Spread,
    double Volume,
    int Quantity,
    bool Purchased);

/// <summary>A direction group: lines that share the same route and price sides.</summary>
/// <param name="Key">Stable group key (from|fromMode|to|toMode).</param>
/// <param name="Label">Human-readable route label.</param>
/// <param name="Lines">Lines in this group.</param>
public sealed record CartGroup(
    string Key,
    string Label,
    IReadOnlyList<CartLine> Lines);

/// <summary>Trade cart storage (v1 data/trade_cart.json).</summary>
/// <remarks>
/// <para>
/// The cart is a scratch pad the user fills while scanning the market, then reads
/// while typing orders into the game. It is deliberately a plain JSON file rather
/// than a table: it holds a handful of lines, has no joins needs, and surviving a
/// database rebuild is a feature, not an accident.
/// </para>
/// <para>
/// Lines are grouped by <b>direction</b> (from/to hub plus which side of the book is
/// used on each end). A->B, B->A and B->C are different trades and must not be
/// summed together, so each gets its own subtotal.
/// </para>
/// </remarks>
public interface ITradeCartStore
{
    /// <summary>Read the cart, grouped by direction.</summary>
    /// <returns>Groups; empty when the cart is empty or unreadable.</returns>
    /// <remarks>
    /// A malformed file yields an empty cart instead of throwing: a scratch pad that
    /// crashes the page is worse than one that lost its contents.
    /// </remarks>
    IReadOnlyList<CartGroup> Load();

    /// <summary>Set the quantity of one line.</summary>
    /// <param name="typeId">Item type id.</param>
    /// <param name="groupKey">Group key.</param>
    /// <param name="quantity">New quantity; values below 1 are clamped to 1.</param>
    /// <returns>True when a line changed.</returns>
    bool SetQuantity(int typeId, string groupKey, int quantity);

    /// <summary>Toggle the purchased flag of one line.</summary>
    /// <param name="typeId">Item type id.</param>
    /// <param name="groupKey">Group key.</param>
    /// <returns>True when a line changed.</returns>
    bool TogglePurchased(int typeId, string groupKey);

    /// <summary>Remove one line.</summary>
    /// <param name="typeId">Item type id.</param>
    /// <param name="groupKey">Group key.</param>
    /// <returns>True when a line was removed.</returns>
    bool Remove(int typeId, string groupKey);

    /// <summary>Drop every line already marked as bought.</summary>
    /// <returns>How many lines were removed.</returns>
    int ClearPurchased();
}