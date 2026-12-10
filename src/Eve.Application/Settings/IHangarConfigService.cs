namespace Eve.Application.Settings;

/// <summary>One hangar's industry configuration.</summary>
/// <param name="HangarId">Primary key in <c>user.hangars</c>.</param>
/// <param name="Name">Display name.</param>
/// <param name="SolarSystemId">System the hangar sits in; null when unknown.</param>
/// <param name="FacilityType">Stored facility type, e.g. <c>npc</c> / <c>raitaru</c>.</param>
/// <param name="FacilityTaxPercent">Stored tax **percentage** (1.0 means 1%), or null when unset.</param>
/// <param name="RigTypeIds">Configured rig type ids.</param>
/// <remarks>
/// <para>
/// The tax is kept as the stored percentage rather than a fraction, because that is what
/// the row holds and the settings UI edits it that way. Conversion to a fraction happens
/// once, in <c>FacilityBonuses.TaxFraction</c>, where it is tested.
/// </para>
/// </remarks>
public sealed record HangarIndustryConfig(
    long HangarId,
    string Name,
    int? SolarSystemId,
    string FacilityType,
    double? FacilityTaxPercent,
    IReadOnlyList<int> RigTypeIds)
{
    /// <summary>Whether a structure (rather than an NPC station) provides the bonuses.</summary>
    public bool IsStructure => !string.Equals(FacilityType, "npc", StringComparison.OrdinalIgnoreCase);
}

/// <summary>Multipliers a hangar applies to a job.</summary>
/// <param name="Material">Material multiplier, structure and rigs combined.</param>
/// <param name="Time">Time multiplier.</param>
/// <param name="Cost">Job-installation cost multiplier.</param>
/// <param name="TaxFraction">Facility tax as a fraction, ready for the fee formulas.</param>
/// <param name="Source">Where the numbers came from, for the UI to explain itself.</param>
public sealed record HangarMultipliers(
    double Material,
    double Time,
    double Cost,
    double TaxFraction,
    string Source)
{
    /// <summary>Multipliers for a hangar that has no configuration at all.</summary>
    /// <remarks>
    /// NPC station, default tax, no rigs -- the same numbers v2 used to hardcode. Keeping
    /// this named makes it obvious where the old behaviour went.
    /// </remarks>
    public static readonly HangarMultipliers Unconfigured = new(1.0, 1.0, 1.0, 0.0025, "未配置（NPC 默认）");
}

/// <summary>Reads and writes hangar industry configuration.</summary>
/// <remarks>
/// <para>
/// Replaces the hardcoded 0.25% facility tax that every v2 calculation used. That constant
/// is correct only for an NPC station; a Sotiyo with rigs differs by tens of percent, so
/// every blueprint cost and plan profit was wrong for anyone using a structure.
/// </para>
/// <para>
/// Only the owning application writes here; reads are safe to call from any query.
/// </para>
/// </remarks>
public interface IHangarConfigService
{
    /// <summary>Read every hangar's configuration.</summary>
    /// <param name="cancellationToken">Cancellation token.</param>
    /// <returns>Configurations, ordered by hangar id.</returns>
    Task<IReadOnlyList<HangarIndustryConfig>> ListAllAsync(CancellationToken cancellationToken = default);

    /// <summary>Read one hangar's configuration.</summary>
    /// <param name="hangarId">Hangar id.</param>
    /// <param name="cancellationToken">Cancellation token.</param>
    /// <returns>The configuration, or null when the hangar does not exist.</returns>
    Task<HangarIndustryConfig?> GetAsync(long hangarId, CancellationToken cancellationToken = default);

    /// <summary>Resolve the multipliers a hangar applies.</summary>
    /// <param name="hangarId">Hangar id, or null for an unconfigured job.</param>
    /// <param name="cancellationToken">Cancellation token.</param>
    /// <returns>The multipliers; never null.</returns>
    /// <remarks>
    /// Never throws for a missing hangar: an unconfigured job is the common case here (two of
    /// three hangars are NPC with NULL tax), and making callers handle that would push the
    /// fallback into every query.
    /// </remarks>
    Task<HangarMultipliers> GetMultipliersAsync(long? hangarId, CancellationToken cancellationToken = default);

    /// <summary>Update a hangar's industry configuration.</summary>
    /// <param name="config">New values; only facility type, tax and rigs are written.</param>
    /// <param name="cancellationToken">Cancellation token.</param>
    /// <returns>The updated configuration.</returns>
    /// <remarks>Writes in one explicit transaction. Name is not touched: it belongs to the inventory side.</remarks>
    Task<HangarIndustryConfig> SaveAsync(HangarIndustryConfig config, CancellationToken cancellationToken = default);
}