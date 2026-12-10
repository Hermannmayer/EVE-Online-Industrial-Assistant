using Eve.Domain.Capacity;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Matching pending plans to free industry lines.</summary>
/// <remarks>
/// The launcher answers "which of these should I start now". Getting it wrong starts a job on
/// a full line, or moves work to a character who then has to haul the materials.
/// </remarks>
public sealed class LauncherPlannerTests
{
    private static LauncherSlot Free(string character, string line, int free) => new(character, line, free);

    private static LauncherCandidate Job(long id, string? activity, double isk, string? character = null, string name = "产物")
        => new(id, name, character, activity, isk);

    [Fact]
    public void HighestIskPerHourIsPlacedFirst()
    {
        var result = LauncherPlanner.Plan(
            [Free("甲", CapacityLine.Manufacturing, 1)],
            [Job(1, "manufacturing", 100), Job(2, "manufacturing", 900)]);

        Assert.Single(result.Assignments);
        Assert.Equal(2, result.Assignments[0].PlanId);
        Assert.Single(result.Skipped);
        Assert.Equal(1, result.Skipped[0].Candidate.PlanId);
    }

    [Fact]
    public void TieIsBrokenByPlanIdSoTheOrderIsStable()
    {
        var slots = new[] { Free("甲", CapacityLine.Manufacturing, 1) };
        var jobs = new[] { Job(7, "manufacturing", 500), Job(3, "manufacturing", 500) };

        var first = LauncherPlanner.Plan(slots, jobs);
        var second = LauncherPlanner.Plan(slots, jobs);

        Assert.Equal(3, first.Assignments[0].PlanId);
        Assert.Equal(first.Assignments[0].PlanId, second.Assignments[0].PlanId);
    }

    [Fact]
    public void PlanGoesToItsOwnCharacterWhenThatLineIsFree()
    {
        var result = LauncherPlanner.Plan(
            [Free("甲", CapacityLine.Manufacturing, 1), Free("乙", CapacityLine.Manufacturing, 1)],
            [Job(1, "manufacturing", 100, character: "乙")]);

        Assert.Equal("乙", result.Assignments[0].Character);
    }

    [Fact]
    public void PlanMovesToAnotherCharacterOnlyWhenItsOwnLineIsFull()
    {
        var result = LauncherPlanner.Plan(
            [Free("甲", CapacityLine.Manufacturing, 0), Free("乙", CapacityLine.Manufacturing, 1)],
            [Job(1, "manufacturing", 100, character: "甲")]);

        Assert.Single(result.Assignments);
        Assert.Equal("乙", result.Assignments[0].Character);
    }

    [Fact]
    public void ResearchNeverTakesAManufacturingLine()
    {
        var result = LauncherPlanner.Plan(
            [Free("甲", CapacityLine.Manufacturing, 5)],
            [Job(1, "copying", 100), Job(2, "researching_material_efficiency", 90)]);

        Assert.Empty(result.Assignments);
        Assert.Equal(2, result.Skipped.Count);
    }

    [Theory]
    [InlineData("manufacturing", "manufacturing")]
    [InlineData("reaction", "reaction")]
    [InlineData("copying", "research")]
    [InlineData("invention", "research")]
    [InlineData("researching_technology", "research")]
    [InlineData("MANUFACTURING", "manufacturing")]
    public void ActivityMapsToTheRightLine(string activity, string expected)
    {
        Assert.Equal(expected, LauncherPlanner.LineOf(activity));
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("mystery_activity")]
    public void UnknownActivityIsNotGuessed(string? activity)
    {
        // 猜成制造会把科研任务塞到制造产线上，那是根本开不起来的。
        Assert.Null(LauncherPlanner.LineOf(activity));
    }

    [Fact]
    public void UnknownActivityIsSkippedWithAReason()
    {
        var result = LauncherPlanner.Plan(
            [Free("甲", CapacityLine.Manufacturing, 5)],
            [Job(1, "mystery", 100)]);

        Assert.Empty(result.Assignments);
        Assert.Contains("不认识", result.Skipped[0].Reason, StringComparison.Ordinal);
        Assert.Contains("mystery", result.Skipped[0].Reason, StringComparison.Ordinal);
    }

    [Fact]
    public void SlotsAreNotOverbooked()
    {
        var result = LauncherPlanner.Plan(
            [Free("甲", CapacityLine.Manufacturing, 2)],
            [Job(1, "manufacturing", 300), Job(2, "manufacturing", 200), Job(3, "manufacturing", 100)]);

        Assert.Equal(2, result.Assignments.Count);
        Assert.Single(result.Skipped);
        Assert.Contains("已满", result.Skipped[0].Reason, StringComparison.Ordinal);
    }

    [Fact]
    public void DuplicateSlotRowsForTheSameLineAreSummed()
    {
        var result = LauncherPlanner.Plan(
            [Free("甲", CapacityLine.Manufacturing, 1), Free("甲", CapacityLine.Manufacturing, 1)],
            [Job(1, "manufacturing", 300), Job(2, "manufacturing", 200)]);

        Assert.Equal(2, result.Assignments.Count);
    }

    [Fact]
    public void ZeroOrNegativeSlotsAreIgnored()
    {
        var result = LauncherPlanner.Plan(
            [Free("甲", CapacityLine.Manufacturing, 0), Free("乙", CapacityLine.Manufacturing, -3)],
            [Job(1, "manufacturing", 100)]);

        Assert.Empty(result.Assignments);
        Assert.Single(result.Skipped);
    }

    [Fact]
    public void NoCandidatesMeansNoWork()
    {
        var result = LauncherPlanner.Plan([Free("甲", CapacityLine.Manufacturing, 3)], []);

        Assert.Empty(result.Assignments);
        Assert.Empty(result.Skipped);
    }

    [Fact]
    public void AssignmentCarriesTheIskPerHourForDisplay()
    {
        var result = LauncherPlanner.Plan(
            [Free("甲", CapacityLine.Reaction, 1)],
            [Job(1, "reaction", 1234.5)]);

        Assert.Equal(1234.5, result.Assignments[0].IskPerHour);
        Assert.Equal(CapacityLine.Reaction, result.Assignments[0].Line);
    }
}
