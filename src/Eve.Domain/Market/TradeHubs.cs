namespace Eve.Domain.Market;

/// <summary>One trade hub: the region its market data lives in, plus a display name.</summary>
/// <param name="RegionId">Region id used to key price queries.</param>
/// <param name="Name">Short name used in tables, e.g. 吉他.</param>
/// <param name="FullName">Name with the region in brackets, for selectors.</param>
public sealed record TradeHub(int RegionId, string Name, string FullName);

/// <summary>The trade hubs this program reads prices from.</summary>
/// <remarks>
/// <para>
/// Single source of truth. Before this existed the region ids were copied into the market
/// page, the watchlist and the contract refresh, and they drifted: the market page listed
/// Hek as region 10000042 while the downloaded prices live in 10000028, so choosing Hek
/// there returned an empty table with no explanation.
/// </para>
/// <para>
/// Verified against the database rather than from memory:
/// <c>SELECT region_id, COUNT(*) FROM market_prices GROUP BY region_id</c> returns exactly
/// these five regions -- 10000042 is absent, so it cannot be the right key for Hek here.
/// Re-run that query before changing any id below.
/// </para>
/// </remarks>
public static class TradeHubs
{
    /// <summary>吉他 / 伏尔戈.</summary>
    public static TradeHub Jita { get; } = new(10000002, "吉他", "吉他（伏尔戈）");

    /// <summary>艾玛 / 多美.</summary>
    public static TradeHub Amarr { get; } = new(10000043, "艾玛", "艾玛（多美）");

    /// <summary>多迪克斯 / 金纳泽.</summary>
    public static TradeHub Dodixie { get; } = new(10000032, "多迪克斯", "多迪克斯（金纳泽）");

    /// <summary>海瑟 / 西玛特尔.</summary>
    public static TradeHub Rens { get; } = new(10000030, "海瑟", "海瑟（西玛特尔）");

    /// <summary>赫克 / 摩登赫斯.</summary>
    /// <remarks>
    /// The region is 摩登赫斯 (Molden Heath), not 美特伯里斯: the downloaded prices for Hek
    /// are stored under 10000028. Using 10000042, as an earlier version of the market page
    /// did, silently yields no rows.
    /// </remarks>
    public static TradeHub Hek { get; } = new(10000028, "赫克", "赫克（摩登赫斯）");

    /// <summary>Every hub, in the order they are shown.</summary>
    public static IReadOnlyList<TradeHub> All { get; } = [Jita, Amarr, Dodixie, Rens, Hek];

    /// <summary>Name for a region id.</summary>
    /// <param name="regionId">Region id.</param>
    /// <returns>Short name; the id as text when unknown, so an unexpected region is visible rather than blank.</returns>
    public static string NameOf(int regionId)
        => All.FirstOrDefault(hub => hub.RegionId == regionId)?.Name
           ?? regionId.ToString(System.Globalization.CultureInfo.InvariantCulture);
}