using Eve.Domain.Industry;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Structure base multipliers and rig stacking.</summary>
/// <remarks>
/// These pin the two places this feature can go silently wrong: the unit of the stored tax
/// rate (a factor of 100), and whether rigs stack multiplicatively or additively.
/// </remarks>
public sealed class FacilityBonusesTests
{
    [Theory]
    [InlineData("npc", 1.0, 1.0, 1.0)]
    [InlineData("raitaru", 0.99, 0.97, 0.85)]
    [InlineData("azbel", 0.99, 0.96, 0.80)]
    [InlineData("sotiyo", 0.99, 0.95, 0.70)]
    public void FacilityTypesMatchV1(string facility, double mat, double cost, double time)
    {
        var baseBonuses = FacilityBonuses.For(facility);

        Assert.Equal(mat, baseBonuses.Material);
        Assert.Equal(cost, baseBonuses.Cost);
        Assert.Equal(time, baseBonuses.Time);
    }

    [Theory]
    [InlineData("Raitaru")]
    [InlineData("  AZBEL  ")]
    [InlineData("Sotiyo")]
    public void FacilityTypeCasingAndWhitespaceAreIgnored(string facility)
    {
        Assert.True(FacilityBonuses.For(facility).Material < 1.0);
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("athanor")]
    public void UnknownFacilityFallsBackToNpc(string? facility)
    {
        // Falling back to "no bonus" instead would make every cost wrong by up to 30%.
        Assert.Equal(FacilityBonuses.NpcStation, FacilityBonuses.For(facility));
    }

    [Fact]
    public void RigsStackMultiplicativelyNotAdditively()
    {
        // Two -2% rigs give 0.98 * 0.98 = 0.9604, not 0.96. Additive stacking drifts from
        // the game at three rigs, and the drift looks like a rounding difference.
        var (material, _, _) = FacilityBonuses.CombineRigs([-2.0, -2.0], []);

        Assert.Equal(0.9604, material, 10);
    }

    [Fact]
    public void NoRigsMeansNoChange()
    {
        var (material, time, cost) = FacilityBonuses.CombineRigs([], []);

        Assert.Equal(1.0, material);
        Assert.Equal(1.0, time);
        Assert.Equal(1.0, cost);
    }

    [Fact]
    public void MissingCostBonusesLeaveCostUntouched()
    {
        // ref.structure_rigs on this machine has no cost_bonus column. Treating it as zero
        // keeps cost unchanged instead of inventing a discount that is not in the data.
        var (_, _, cost) = FacilityBonuses.CombineRigs([-2.0], [-20.0]);

        Assert.Equal(1.0, cost);
    }

    [Theory]
    [InlineData(null, 0.0025, 0.0025)]   // 未配置 → NPC 默认
    [InlineData(1.0, 0.0025, 0.01)]      // 1% → 0.01
    [InlineData(0.0, 0.0025, 0.0)]       // 明确 0% → 0
    [InlineData(2.5, 0.0025, 0.025)]
    public void TaxIsStoredAsPercentAndUsedAsFraction(
        double? storedPercent,
        double defaultFraction,
        double expected)
    {
        // The real database holds 1.0 for a Raitaru configured at 1%. Passing that straight
        // into the fee formulas would charge 100% instead of 1% -- a factor of 100 that
        // produces absurd costs rather than an error.
        Assert.Equal(expected, FacilityBonuses.TaxFraction(storedPercent, defaultFraction), 10);
    }

    [Fact]
    public void UnconfiguredTaxUsesDefaultNotZero()
    {
        // Unset is the normal case (every hangar here has NULL). Zero would under-report.
        Assert.Equal(0.0025, FacilityBonuses.TaxFraction(null, 0.0025));
    }
}