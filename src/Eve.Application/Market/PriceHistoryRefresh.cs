namespace Eve.Application.Market;

/// <summary>Outcome of a price-history refresh.</summary>
/// <param name="TypesRequested">How many item types were considered.</param>
/// <param name="TypesSkipped">How many were skipped because their cache was still current.</param>
/// <param name="TypesFetched">How many actually hit the network.</param>
/// <param name="RowsWritten">How many daily rows were written.</param>
public sealed record HistoryRefreshResult(
    int TypesRequested,
    int TypesSkipped,
    int TypesFetched,
    int RowsWritten);

/// <summary>Fetches daily price history from ESI into mkt.price_history.</summary>
/// <remarks>
/// <para>
/// Separate from <see cref="IPriceRefreshService"/>, which fills the current order book.
/// History is a different endpoint with a different update cadence, and it is the only
/// source behind the market-pulse chart and <c>MarketAnalyzer</c>.
/// </para>
/// <para>
/// **ESI updates history once a day at about 11:05 UTC.** Re-fetching before that point
/// returns the same rows, so each type is skipped until the daily rollover passes --
/// measured against the rollover instant, not against the last click, otherwise a user
/// refreshing at 11:04 and again at 11:06 would pull everything twice.
/// </para>
/// </remarks>
public interface IPriceHistoryRefreshService
{
    /// <summary>Refresh history for the given types.</summary>
    /// <param name="typeIds">Item types to refresh; null means every type already tracked.</param>
    /// <param name="regionId">Market region.</param>
    /// <param name="cancellationToken">Cancellation.</param>
    /// <returns>Counts describing what happened.</returns>
    /// <remarks>
    /// Writes to mkt.price_history. Network failures for individual types are counted as
    /// skipped rather than aborting the batch: one bad type must not stop the update.
    /// </remarks>
    Task<HistoryRefreshResult> RefreshAsync(
        IReadOnlyCollection<int>? typeIds = null,
        int regionId = 10000002,
        CancellationToken cancellationToken = default);
}