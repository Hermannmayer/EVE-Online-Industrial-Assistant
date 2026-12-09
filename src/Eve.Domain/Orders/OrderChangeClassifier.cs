namespace Eve.Domain.Orders;

/// <summary>Kind of change detected between two order snapshots.</summary>
public enum OrderChangeKind
{
    /// <summary>The order disappeared: filled or cancelled. Volume is the old remainder.</summary>
    Gone,

    /// <summary>The order is still there but its remainder shrank: partially filled.</summary>
    Partial,
}

/// <summary>One detected change between two order snapshots.</summary>
/// <param name="OrderId">Order id.</param>
/// <param name="Name">Item name.</param>
/// <param name="IsBuy">True for a buy order.</param>
/// <param name="Price">Unit price.</param>
/// <param name="Volume">Quantity that moved.</param>
/// <param name="Delta">Wallet effect if treated as filled: sell positive, buy negative.</param>
/// <param name="Kind">Change kind.</param>
/// <param name="NewRemain">Remainder after a partial fill; null for a disappeared order.</param>
public sealed record OrderChange(
    long OrderId,
    string Name,
    bool IsBuy,
    double Price,
    long Volume,
    double Delta,
    OrderChangeKind Kind,
    long? NewRemain);

/// <summary>Classifies what changed between two order snapshots.</summary>
/// <remarks>
/// <para>
/// Ported from v1 <c>classify_order_changes</c>. Pure: two dictionaries in, a list out.
/// </para>
/// <para>
/// **A new order is not a change.** Placing an order already moved the wallet, so
/// counting it again would double the effect. Only disappeared and shrunk orders count.
/// </para>
/// <para>
/// The delta is the raw wallet effect: sells add, buys subtract, and **fees are not
/// deducted** because the game settles broker fees and sales tax separately at the time
/// of the trade.
/// </para>
/// </remarks>
public static class OrderChangeClassifier
{
    /// <summary>Classify changes.</summary>
    /// <param name="before">Stored orders before the import, keyed by order id.</param>
    /// <param name="after">Stored orders after the import, keyed by order id.</param>
    /// <returns>Changes, in the order the before-snapshot enumerates them.</returns>
    /// <remarks>
    /// Callers must pass snapshots limited to the ownership groups this import covered.
    /// Comparing against the whole table would mark other characters' orders as filled
    /// and then move the wallet for trades that never happened.
    /// </remarks>
    public static IReadOnlyList<OrderChange> Classify(
        IReadOnlyDictionary<long, ParsedOrder> before,
        IReadOnlyDictionary<long, ParsedOrder> after)
    {
        ArgumentNullException.ThrowIfNull(before);
        ArgumentNullException.ThrowIfNull(after);

        var changes = new List<OrderChange>();
        foreach (var (orderId, old) in before)
        {
            if (old.VolumeRemain <= 0)
            {
                // Nothing left to fill: nothing to report.
                continue;
            }

            if (!after.TryGetValue(orderId, out var current))
            {
                changes.Add(Build(orderId, old, OrderChangeKind.Gone, old.VolumeRemain, null));
                continue;
            }

            var filled = old.VolumeRemain - current.VolumeRemain;
            if (filled > 0)
            {
                changes.Add(Build(orderId, old, OrderChangeKind.Partial, filled, current.VolumeRemain));
            }
        }

        return changes;
    }

    private static OrderChange Build(
        long orderId,
        ParsedOrder order,
        OrderChangeKind kind,
        long volume,
        long? newRemain)
    {
        var name = string.IsNullOrWhiteSpace(order.TypeName)
            ? "#" + order.TypeId.ToString(System.Globalization.CultureInfo.InvariantCulture)
            : order.TypeName;

        return new OrderChange(
            orderId,
            name,
            order.IsBuy,
            order.Price,
            volume,
            Math.Round(volume * order.Price * (order.IsBuy ? -1.0 : 1.0), 2),
            kind,
            newRemain);
    }
}