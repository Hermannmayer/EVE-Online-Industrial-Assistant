namespace Eve.Application.Queries;

/// <summary>Inputs for the manufacturable-item scan.</summary>
/// <param name="RegionId">Region prices are read from.</param>
/// <param name="MaterialPriceType">Which quote pays for materials: buy or sell.</param>
/// <param name="ProductPriceType">Which quote the product sells at.</param>
/// <param name="MeLevel">Material efficiency assumed for every blueprint.</param>
/// <param name="MaxResults">How many rows to return after sorting by score.</param>
/// <remarks>
/// ME defaults to 0 because the scan answers "what is worth building", before any
/// particular copy exists. Scoring at a friendlier ME would flatter items the user
/// cannot actually build that efficiently yet.
/// </remarks>
public sealed record ScoringParams(
    int RegionId = 10000002,
    string MaterialPriceType = "buy",
    string ProductPriceType = "sell",
    int MeLevel = 0,
    int MaxResults = 300);

/// <summary>One scored manufacturable item.</summary>
/// <param name="BlueprintTypeId">Blueprint id.</param>
/// <param name="TypeId">Product id.</param>
/// <param name="Name">Product name.</param>
/// <param name="Score">Combined score from the domain formula.</param>
/// <param name="ProfitPerRun">Profit for one run.</param>
/// <param name="MarginPercent">Profit as a percentage of revenue.</param>
/// <param name="IskPerHour">Profit divided by production time.</param>
/// <param name="CostPerUnit">Material cost per unit produced.</param>
/// <param name="OutputQuantity">Units produced by one run.</param>
/// <param name="Status">The domain's verdict string, e.g. profitable or loss.</param>
public sealed record ScoredItemRow(
    int BlueprintTypeId,
    int TypeId,
    string Name,
    double Score,
    double ProfitPerRun,
    double MarginPercent,
    double IskPerHour,
    double CostPerUnit,
    int OutputQuantity,
    string Status);

/// <summary>Ranks every manufacturable item by expected profitability.</summary>
/// <remarks>
/// The arithmetic lives in <c>Eve.Domain.Scoring.ScoringFormulas</c>, already aligned
/// with v1 over 231 comparison points; this type only gathers inputs and sorts. A second
/// implementation of the score would drift from the domain one and make the same item
/// rank differently on two screens.
/// </remarks>
public interface IScoringQuery
{
    /// <summary>Score every manufacturable blueprint.</summary>
    /// <param name="parameters">Scan settings; null uses the defaults.</param>
    /// <returns>Rows sorted by score, highest first.</returns>
    /// <remarks>Items with no product price are skipped: an unknown price cannot be scored, and scoring it at zero would rank it first.</remarks>
    IReadOnlyList<ScoredItemRow> Scan(ScoringParams? parameters = null);
}