namespace Eve.Domain.Formulas;

/// <summary>One thing an ore or scrap item breaks down into.</summary>
/// <param name="TypeId">Material type id.</param>
/// <param name="Name">Material name.</param>
/// <param name="BaseQuantity">Units produced per unit refined at 100% yield.</param>
/// <param name="UnitPrice">Sell price at the chosen hub; 0 when there is no listing.</param>
public sealed record RefineMaterialLine(
    int TypeId,
    string Name,
    double BaseQuantity,
    double UnitPrice);

/// <summary>One produced material after the yield is applied.</summary>
/// <param name="TypeId">Material type id.</param>
/// <param name="Name">Material name.</param>
/// <param name="Quantity">Units produced.</param>
/// <param name="UnitPrice">Sell price used.</param>
/// <param name="Total">Quantity times price.</param>
public sealed record RefineOutputLine(
    int TypeId,
    string Name,
    double Quantity,
    double UnitPrice,
    double Total);

/// <summary>Result of refining one item.</summary>
/// <param name="YieldRate">Yield applied (0-1).</param>
/// <param name="Output">Produced materials.</param>
/// <param name="TotalValue">Sum of output totals.</param>
/// <param name="InputValue">What the refined input was worth.</param>
/// <param name="Profit">Output value minus input value.</param>
/// <param name="MarginPercent">Profit as a percentage of input value; 0 when input is free.</param>
public sealed record RefineOutcome(
    double YieldRate,
    IReadOnlyList<RefineOutputLine> Output,
    double TotalValue,
    double InputValue,
    double Profit,
    double MarginPercent);

/// <summary>Refining arithmetic, separated from data access.</summary>
/// <remarks>
/// <para>
/// Port of v1 <c>services/refining_service.py :: calc_value</c> after its two queries have
/// run. Kept pure so the numbers can be tested without a database.
/// </para>
/// <para>
/// Rounding matches Python's <c>round()</c> -- <see cref="Math.Round(double, int)"/> uses
/// midpoint-to-even by default, which is what Python does. Using away-from-zero would move
/// every half-cent and make totals differ from v1.
/// </para>
/// </remarks>
public static class RefineMath
{
    /// <summary>Units consumed by one reprocessing batch.</summary>
    /// <remarks>
    /// <para>
    /// SDE typeMaterials stores the output of reprocessing 100 units, not one. v1's refine
    /// panel forgot to divide by this, so every ore looked like thousands of percent profit --
    /// Plagioclase came out at 6,589% where the real answer is a loss.
    /// </para>
    /// <para>
    /// The project's own arbitrage research script uses the same convention
    /// (research/analysis/06_refine.py costs a batch as price * 100), so this constant is the
    /// verified reading rather than a guess.
    /// </para>
    /// </remarks>
    public const double BatchSize = 100;

    /// <summary>Compute what refining an item yields.</summary>
    /// <param name="inputUnitPrice">Sell price of the item being refined.</param>
    /// <param name="inputQuantity">How many units are refined.</param>
    /// <param name="yieldRate">Yield from <see cref="MarketFormulas.CalcRefiningYield"/> (0-1).</param>
    /// <param name="materials">Breakdown of one unit at 100% yield.</param>
    /// <returns>Output lines and totals.</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static RefineOutcome Compute(
        double inputUnitPrice,
        long inputQuantity,
        double yieldRate,
        IReadOnlyList<RefineMaterialLine> materials)
    {
        ArgumentNullException.ThrowIfNull(materials);

        if (materials.Count == 0)
        {
            return new RefineOutcome(yieldRate, [], 0, Round2(inputUnitPrice * inputQuantity), 0, 0);
        }

        var output = new List<RefineOutputLine>(materials.Count);
        var totalValue = 0.0;

        // Whole units are not necessarily whole batches, but yield is proportional, so a
        // partial batch is computed as a fraction instead of rounding up to a whole one.
        var batches = inputQuantity / BatchSize;

        foreach (var material in materials)
        {
            var quantity = material.BaseQuantity * yieldRate * batches;
            var total = Round2(quantity * material.UnitPrice);
            output.Add(new RefineOutputLine(
                material.TypeId,
                material.Name,
                Round2(quantity),
                material.UnitPrice,
                total));
            totalValue += total;
        }

        var inputValue = Round2(inputUnitPrice * inputQuantity);
        var profit = Round2(totalValue - inputValue);

        // No input value means the price is unknown, not that refining is infinitely
        // profitable; v1 returns 0 here and so do we.
        var margin = inputValue > 0 ? Round2(profit / inputValue * 100) : 0;

        return new RefineOutcome(
            Round2(yieldRate),
            output,
            Round2(totalValue),
            inputValue,
            profit,
            margin);
    }

    /// <summary>Two-decimal rounding matching Python's round().</summary>
    /// <param name="value">Value to round.</param>
    /// <returns>Rounded value.</returns>
    private static double Round2(double value) => Math.Round(value, 2);
}