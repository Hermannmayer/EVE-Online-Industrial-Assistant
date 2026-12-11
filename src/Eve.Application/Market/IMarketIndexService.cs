using Eve.Domain.Market;

namespace Eve.Application.Market;

/// <summary>Computes the five-index market pulse snapshot.</summary>
public interface IMarketIndexService
{
    /// <summary>Compute the five market indices for the given region.</summary>
    /// <param name="regionId">Market region id (defaults to The Forge = 10000002).</param>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>Computed five-index snapshot.</returns>
    Task<MarketIndexSnapshot> ComputeSnapshotAsync(int regionId = 10000002, CancellationToken ct = default);
}
