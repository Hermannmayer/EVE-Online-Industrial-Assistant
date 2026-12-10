using Eve.Domain.Capacity;
using Eve.Domain.Skills;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Industry line caps and category-to-line mapping.</summary>
/// <remarks>
/// The cap formula is 1 + both skill levels, and the base line matters: a fresh
/// character can still run one job. A cap of zero would make the usage panel report
/// every character as over capacity.
/// </remarks>
public sealed class CapacityLineTests
{
    /// <summary>Skills of a real character from this machine's char_config.json.</summary>
    private static readonly Dictionary<string, int> FullyTrained = new(StringComparer.Ordinal)
    {
        [SkillKeys.AdvancedMassProduction] = 5,
        [SkillKeys.MassProduction] = 5,
        [SkillKeys.LaboratoryOperation] = 5,
        [SkillKeys.AdvancedLaboratoryOperation] = 5,
        [SkillKeys.MassReactions] = 0,
        [SkillKeys.AdvancedMassReactions] = 0,
    };

    [Fact]
    public void UntrainedCharacterStillHasOneLine()
    {
        Assert.Equal(1, CapacityLine.MaxLines(CapacityLine.Manufacturing, new Dictionary<string, int>()));
        Assert.Equal(1, CapacityLine.MaxLines(CapacityLine.Research, null));
    }

    [Fact]
    public void LevelFiveInBothSkillsGivesEleven()
    {
        Assert.Equal(11, CapacityLine.MaxLines(CapacityLine.Manufacturing, FullyTrained));
        Assert.Equal(11, CapacityLine.MaxLines(CapacityLine.Research, FullyTrained));
    }

    [Fact]
    public void ReactionLinesUseTheirOwnSkillPair()
    {
        // Manufacturing at 5/5 must not leak into the reaction cap.
        Assert.Equal(1, CapacityLine.MaxLines(CapacityLine.Reaction, FullyTrained));
    }

    [Fact]
    public void UnknownLineTypeFallsBackToOne()
    {
        Assert.Equal(1, CapacityLine.MaxLines("smelting", FullyTrained));
    }

    [Theory]
    [InlineData("copying", CapacityLine.Research)]
    [InlineData("invention", CapacityLine.Research)]
    [InlineData("reaction", CapacityLine.Reaction)]
    [InlineData("manufacturing", CapacityLine.Manufacturing)]
    [InlineData(null, CapacityLine.Manufacturing)]
    [InlineData("something-new", CapacityLine.Manufacturing)]
    public void CategoryMapsToItsLineType(string? category, string expected)
    {
        Assert.Equal(expected, CapacityLine.ForCategory(category));
    }

    [Fact]
    public void LabelsAreTheChineseOnesThePanelShows()
    {
        Assert.Equal("制造", CapacityLine.Label(CapacityLine.Manufacturing));
        Assert.Equal("科研", CapacityLine.Label(CapacityLine.Research));
        Assert.Equal("反应", CapacityLine.Label(CapacityLine.Reaction));
    }
}