namespace Eve.Application.Queries;

/// <summary>One row of the market movers board, with its display name.</summary>
/// <param name="TypeId">Item type id.</param>
/// <param name="Name">Item display name.</param>
/// <param name="Price">Window price.</param>
/// <param name="ChangePercent">Change versus the previous window.</param>
/// <param name="Volume">Average daily volume.</param>
/// <param name="VolumeRatio">Recent volume versus the 30-day average; null when undefined.</param>
/// <param name="Extreme">Whether the move is large enough to flag.</param>
public sealed record MoverRow(
    int TypeId,
    string Name,
    double Price,
    double ChangePercent,
    double Volume,
    double? VolumeRatio,
    bool Extreme);

/// <summary>The movers board plus the reason it may be empty.</summary>
/// <param name="Rows">Rows sorted by absolute change.</param>
/// <param name="NewestDate">Newest history date present for the region; null when there is no history.</param>
/// <param name="StaleDays">How many days old that newest date is, relative to today.</param>
/// <remarks>
/// An empty board has three very different causes -- no history fetched yet, history that
/// stopped updating, or a genuinely quiet market. Reporting the newest date lets the page
/// say which one it is instead of showing a blank list the user cannot interpret.
/// </remarks>
public sealed record MoverBoard(
    IReadOnlyList<MoverRow> Rows,
    string? NewestDate,
    int? StaleDays,
    string? AnchorDate = null)
{
    /// <summary>Whether the history is old enough that the board is misleading.</summary>
    /// <remarks>Two days of lag is normal (ESI publishes late); a week is not.</remarks>
    public bool IsStale => StaleDays is > 2;

    /// <summary>Whether the window had to fall back to the last day that has data.</summary>
    /// <remarks>
    /// Anchoring on today is right when the history is current. When it is not, an empty
    /// board says nothing about whether the market was quiet or the data is simply missing.
    /// Falling back keeps the board useful and <see cref="AnchorDate"/> keeps it honest.
    /// </remarks>
    public bool UsedFallbackAnchor => AnchorDate is not null;
}

/// <summary>Market movers query: which items moved most over a short window.</summary>
/// <remarks>
/// The arithmetic is <see cref="Eve.Domain.Analytics.MarketMovers"/>; this type only
/// reads history and resolves names. ReDeriving the ranking here would let the board
/// and the analysis disagree.
/// </remarks>
public interface IMoverQuery
{
    /// <summary>List the movers board.</summary>
    /// <param name="days">Window length in days.</param>
    /// <param name="limit">Maximum rows.</param>
    /// <param name="regionId">Market region.</param>
    /// <param name="qualifiedOnly">Keep only items passing the admission test.</param>
    /// <returns>Rows sorted by absolute change.</returns>
    /// <remarks>Read-only, no side effects.</remarks>
    MoverBoard List(
        int days = 3,
        int limit = 50,
        int regionId = 10000002,
        bool qualifiedOnly = false);
}