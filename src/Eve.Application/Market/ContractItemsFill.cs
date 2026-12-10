namespace Eve.Application.Market;

/// <summary>One item inside a public contract.</summary>
/// <param name="RecordId">ESI's record id; unique within a contract.</param>
/// <param name="ItemId">ESI's optional item id; null for most rows.</param>
/// <param name="TypeId">Item type.</param>
/// <param name="Quantity">Units in the contract.</param>
/// <param name="IsIncluded">Whether the item is included in the price.</param>
/// <param name="IsBlueprintCopy">Whether the blueprint is a copy.</param>
/// <param name="MaterialEfficiency">ME of a blueprint copy; 0 otherwise.</param>
/// <param name="TimeEfficiency">TE of a blueprint copy; 0 otherwise.</param>
/// <param name="Runs">Runs on a blueprint copy; 1 for everything else.</param>
public sealed record ContractItemRow(
    long RecordId,
    long? ItemId,
    int TypeId,
    long Quantity,
    bool IsIncluded,
    bool IsBlueprintCopy,
    int MaterialEfficiency,
    int TimeEfficiency,
    int Runs);

/// <summary>Outcome of fetching one contract's items.</summary>
/// <param name="Found">Whether the contract still exists on ESI.</param>
/// <param name="Items">Items; empty when the contract has none.</param>
public sealed record ContractItemsFetch(bool Found, IReadOnlyList<ContractItemRow> Items);

/// <summary>Fetches one contract's item list.</summary>
/// <remarks>
/// Split out from the fill logic so the fill logic can be tested without a network: the
/// interesting behaviour (which contracts to ask for, what to do with a 404, when to record
/// that a contract is done) has nothing to do with HTTP.
/// </remarks>
public interface IContractItemSource
{
    /// <summary>Fetch one contract's items.</summary>
    /// <param name="contractId">Contract to fetch.</param>
    /// <param name="ct">Cancellation.</param>
    /// <returns>The result; <see cref="ContractItemsFetch.Found"/> is false for 404/403.</returns>
    Task<ContractItemsFetch> FetchAsync(long contractId, CancellationToken ct = default);
}

/// <summary>How a fill pass went.</summary>
/// <param name="Requested">Contracts asked about.</param>
/// <param name="Filled">Contracts whose items were written.</param>
/// <param name="Gone">Contracts ESI no longer has (404/403).</param>
/// <param name="Failed">Contracts that errored and stay queued for the next pass.</param>
/// <param name="ItemsWritten">Item rows written.</param>
public sealed record ContractItemsFillResult(
    int Requested,
    int Filled,
    int Gone,
    int Failed,
    int ItemsWritten);

/// <summary>Fetch the missing item lists for public contracts.</summary>
/// <remarks>
/// <para>
/// A contract is only marked fetched once its items were actually written. Failures leave the
/// marker null on purpose: the next pass retries them. Marking on failure would leave a
/// contract permanently itemless, and an itemless contract evaluates as worthless -- it would
/// silently sort to the bottom of every scan.
/// </para>
/// <para>
/// A 404 or 403 means the contract was taken or expired while we were fetching. Those are
/// marked done because retrying cannot succeed, and leaving them queued would let a handful of
/// dead contracts block the queue forever.
/// </para>
/// </remarks>
public interface IContractItemsFiller
{
    /// <summary>Fill the contracts that have no items yet.</summary>
    /// <param name="regionId">Region to fill; null means every region.</param>
    /// <param name="contractType">Contract type to fill; null means every type.</param>
    /// <param name="maxContracts">Upper bound for one pass.</param>
    /// <param name="progress">Progress messages.</param>
    /// <param name="ct">Cancellation.</param>
    /// <returns>Counts for the pass.</returns>
    Task<ContractItemsFillResult> FillMissingAsync(
        int? regionId = null,
        string? contractType = null,
        int maxContracts = 500,
        IProgress<string>? progress = null,
        CancellationToken ct = default);
}
