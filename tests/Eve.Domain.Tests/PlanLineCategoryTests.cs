using Eve.Domain.Planning;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Capacity line each plan activity occupies.</summary>
/// <remarks>
/// The industry page filters by line, so a wrong mapping hides plans from the user instead
/// of failing. These cases pin the three buckets and the fallback.
/// </remarks>
public sealed class PlanLineCategoryTests
{
    [Theory]
    [InlineData("manufacturing", "manufacturing")]
    [InlineData("reaction", "reaction")]
    [InlineData("copying", "research")]
    [InlineData("invention", "research")]
    [InlineData("researching_material_efficiency", "research")]
    [InlineData("researching_time_efficiency", "research")]
    public void ActivitiesMapToTheirLine(string activity, string expected)
    {
        Assert.Equal(expected, PlanActivitySemantics.LineCategory(activity));
    }

    [Theory]
    [InlineData("MANUFACTURING", "manufacturing")]
    [InlineData("Invention", "research")]
    [InlineData("  reaction  ", "reaction")]
    public void CasingAndWhitespaceAreIgnored(string activity, string expected)
    {
        Assert.Equal(expected, PlanActivitySemantics.LineCategory(activity));
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("sorcery")]
    public void UnknownActivitiesFallBackToManufacturing(string? activity)
    {
        // Falling back to research would move an unknown job onto a different production
        // line, where the user has a different number of slots -- the plan would look
        // started when it is not. v1 falls back to manufacturing too.
        Assert.Equal("manufacturing", PlanActivitySemantics.LineCategory(activity));
    }

    [Fact]
    public void ResearchLineNameIsNotAnActivityName()
    {
        // 'research' is both a line name and (in v1) a category name; the line constant must
        // stay stable even if the activity set grows.
        Assert.Equal("research", PlanActivitySemantics.ResearchLine);
    }
}