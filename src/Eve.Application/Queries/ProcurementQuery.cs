using Eve.Domain.Planning;

namespace Eve.Application.Queries;

/// <summary>A single row of the procurement list (with the resolved material name).</summary>
/// <param name="TypeId">Material type id.</param>
/// <param name="Name">Material display name.</param>
/// <param name="Need">Total need across hangars.</param>
/// <param name="Owned">Total stock across hangars.</param>
/// <param name="ToBuy">Quantity still to buy.</param>
/// <param name="Price">Unit price.</param>
/// <param name="Total">Line subtotal.</param>
/// <param name="Volume">Total volume (m3).</param>
/// <param name="Spread">Price spread amount; null when one side has no orders.</param>
public sealed record ProcurementListRow(
    int TypeId,
    string Name,
    double Need,
    double Owned,
    double ToBuy,
    double Price,
    double Total,
    double Volume,
    double? Spread);

/// <summary>The procurement list result.</summary>
/// <param name="Rows">Rows, sorted by type id.</param>
/// <param name="TotalCost">Sum of line subtotals.</param>
/// <param name="TotalVolume">Sum of line volumes.</param>
/// <param name="PlanCount">How many plans contributed demand.</param>
public sealed record ProcurementListResult(
    IReadOnlyList<ProcurementListRow> Rows,
    double TotalCost,
    double TotalVolume,
    int PlanCount);

/// <summary>Procurement list query: what to buy for the plans that are still pending.</summary>
/// <remarks>
/// <para>
/// Mirrors v1 <c>plan_aggregator.aggregate_procurement</c>. The arithmetic lives in
/// <see cref="PlanAggregation"/> (already covered by golden-vector tests); this type only
/// reads rows and feeds them in.
/// </para>
/// <para>
/// Only plans that still need materials contribute demand -- finished ones would add
/// purchases the user does not need, and zero-run lines contribute nothing at all
/// (v1 <c>_plan_total_runs &lt;= 0</c> skip).
/// </para>
/// </remarks>
public interface IProcurementQuery
{
    /// <summary>Build the procurement list.</summary>
    /// <param name="regionId">Market region for pricing.</param>
    /// <returns>Rows plus cost/volume totals.</returns>
    /// <remarks>Read-only, no side effects.</remarks>
    ProcurementListResult Build(int regionId = 10000002);
}