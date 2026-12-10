namespace Eve.Domain.Industry;

/// <summary>Base multipliers of a structure, before rigs.</summary>
/// <param name="Material">Material multiplier (0.99 = 1% less material).</param>
/// <param name="Cost">Job-installation cost multiplier.</param>
/// <param name="Time">Manufacturing time multiplier.</param>
/// <param name="RigSize">Largest rig size the hull accepts; null for NPC stations.</param>
/// <remarks>
/// Values mirror v1 <c>services/hangar_industry_config.py :: STRUCTURE_BASE</c>, which in
/// turn comes from ESI type attributes <c>strEngMatBonus</c> (2600),
/// <c>strEngCostBonus</c> (2601) and <c>strEngTimeBonus</c> (2602).
/// </remarks>
public sealed record FacilityBase(
    double Material,
    double Cost,
    double Time,
    string? RigSize)
{
    /// <summary>Whether the hull can take rigs at all.</summary>
    public bool AcceptsRigs => RigSize is not null;
}

/// <summary>Structure base bonuses and rig multiplier combination.</summary>
/// <remarks>
/// Pure functions: no database, no cache. The rig bonus numbers themselves come from
/// <c>ref.structure_rigs</c>; this type only knows how to combine them, which is the part
/// that has to match v1 exactly.
/// </remarks>
public static class FacilityBonuses
{
    /// <summary>Multipliers for an NPC station: no bonuses at all.</summary>
    /// <remarks>Also the fallback for an unknown facility type -- see <see cref="For"/>.</remarks>
    public static readonly FacilityBase NpcStation = new(1.0, 1.0, 1.0, null);

    /// <summary>Base multipliers for a facility type.</summary>
    /// <param name="facilityType">Stored value, any casing.</param>
    /// <returns>The base multipliers.</returns>
    /// <remarks>
    /// An unknown facility type falls back to the NPC station. The alternative -- no
    /// multiplier at all -- would silently make every cost wrong by up to 30%, which is
    /// exactly the defect this whole feature exists to remove.
    /// </remarks>
    public static FacilityBase For(string? facilityType) =>
        facilityType?.Trim().ToLowerInvariant() switch
        {
            "raitaru" => new FacilityBase(0.99, 0.97, 0.85, "M"),
            "azbel" => new FacilityBase(0.99, 0.96, 0.80, "L"),
            "sotiyo" => new FacilityBase(0.99, 0.95, 0.70, "XL"),
            _ => NpcStation,
        };

    /// <summary>Combine rig bonuses into multipliers, the way v1 does.</summary>
    /// <param name="materialBonuses">Per-rig material bonuses as percentages, e.g. -2.0.</param>
    /// <param name="timeBonuses">Per-rig time bonuses as percentages.</param>
    /// <param name="costBonuses">Per-rig cost bonuses as percentages; may be empty.</param>
    /// <returns>Product multipliers for material, time and cost.</returns>
    /// <remarks>
    /// <para>
    /// Multiplicative stacking, matching v1's <c>Π(1 + bonus/100)</c>: two rigs at -2% give
    /// 0.98 × 0.98, not 0.96. Additive stacking would drift from the game at three rigs.
    /// </para>
    /// <para>
    /// Cost bonuses default to zero because <c>ref.structure_rigs</c> on this machine has no
    /// <c>cost_bonus</c> column. v1 handles that the same way -- treating it as zero keeps the
    /// cost multiplier unchanged instead of inventing a discount.
    /// </para>
    /// </remarks>
    public static (double Material, double Time, double Cost) CombineRigs(
        IEnumerable<double> materialBonuses,
        IEnumerable<double> timeBonuses,
        IEnumerable<double>? costBonuses = null)
    {
        ArgumentNullException.ThrowIfNull(materialBonuses);
        ArgumentNullException.ThrowIfNull(timeBonuses);

        return (
            Product(materialBonuses),
            Product(timeBonuses),
            costBonuses is null ? 1.0 : Product(costBonuses));
    }

    private static double Product(IEnumerable<double> bonuses)
    {
        var result = 1.0;
        foreach (var bonus in bonuses)
        {
            result *= 1.0 + (bonus / 100.0);
        }

        return result;
    }

    /// <summary>Tax rate as a fraction, from the stored percentage.</summary>
    /// <param name="storedPercent">Stored <c>facility_tax</c> (percent), or null when unset.</param>
    /// <param name="defaultFraction">Rate to use when unset.</param>
    /// <returns>Fraction suitable for the fee formulas.</returns>
    /// <remarks>
    /// <para>
    /// <c>user.hangars.facility_tax</c> stores a **percentage**: the real database holds 1.0
    /// for a Raitaru configured at 1%, and v1's <c>domain/scoring.py</c> divides by 100 before
    /// using it. Passing the stored value straight into the formulas would charge 100%.
    /// </para>
    /// <para>
    /// Unset means "use the NPC default" rather than zero: an unconfigured hangar is the
    /// normal case, and zero would under-report every cost.
    /// </para>
    /// </remarks>
    public static double TaxFraction(double? storedPercent, double defaultFraction)
    {
        if (storedPercent is not { } percent)
        {
            return defaultFraction;
        }

        return percent / 100.0;
    }
}