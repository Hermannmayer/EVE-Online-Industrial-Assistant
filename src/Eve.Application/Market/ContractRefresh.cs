namespace Eve.Application.Market;

/// <summary>Outcome of a public-contract refresh.</summary>
/// <param name="RegionsScanned">How many regions were attempted.</param>
/// <param name="ContractsWritten">How many contract rows were inserted or updated.</param>
/// <param name="ContractsRemoved">How many stale contracts were removed.</param>
/// <param name="IncompleteRegions">Regions whose listing came back short.</param>
public sealed record ContractRefreshResult(
    int RegionsScanned,
    int ContractsWritten,
    int ContractsRemoved,
    int IncompleteRegions);

/// <summary>Fetches public contracts from ESI into mkt.public_contracts.</summary>
/// <remarks>
/// <para>
/// Same shape as the price refresh: mkt holds runtime data with no other writer, so
/// without this the contract page freezes at whatever an older importer left behind.
/// </para>
/// <para>
/// **A short listing must never delete anything.** ESI pages can fail halfway; treating
/// a partial result as complete would delete every contract that did not make it into
/// this round, taking their item rows with them and forcing tens of thousands of
/// item requests to be repeated.
/// </para>
/// </remarks>
public interface IContractRefreshService
{
    /// <summary>Refresh public contracts.</summary>
    /// <param name="regionIds">Regions to scan; null means the four trade hubs.</param>
    /// <param name="cancellationToken">Cancellation.</param>
    /// <returns>Counts describing what happened.</returns>
    /// <remarks>Writes to mkt.public_contracts. Never touches contract_items.</remarks>
    Task<ContractRefreshResult> RefreshAsync(
        IReadOnlyCollection<int>? regionIds = null,
        CancellationToken cancellationToken = default);
}