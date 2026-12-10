using Eve.Domain.Formulas;

namespace Eve.Application.Queries;

/// <summary>Refining breakdown of one item, with prices already attached.</summary>
/// <param name="TypeId">Item being refined.</param>
/// <param name="Name">Item name.</param>
/// <param name="UnitPrice">Sell price of one unit of the item.</param>
/// <param name="Materials">What one unit breaks down into at 100% yield.</param>
public sealed record RefineSource(
    int TypeId,
    string Name,
    double UnitPrice,
    IReadOnlyList<RefineMaterialLine> Materials);

/// <summary>Reads refining inputs and outputs with prices.</summary>
/// <remarks>
/// Data only: the arithmetic lives in <c>RefineMath</c> so it can be tested without a database,
/// and the yield comes from <c>MarketFormulas.CalcRefiningYield</c> so there is one formula.
/// </remarks>
public interface IRefineQuery
{
    /// <summary>Read what this item refines into.</summary>
    /// <param name="typeId">Item type id.</param>
    /// <param name="regionId">Hub the prices are read at.</param>
    /// <returns>The breakdown; <see cref="RefineSource.Materials"/> is empty when not refinable.</returns>
    /// <remarks>Pure query, no side effects.</remarks>
    RefineSource Load(int typeId, int regionId);
}