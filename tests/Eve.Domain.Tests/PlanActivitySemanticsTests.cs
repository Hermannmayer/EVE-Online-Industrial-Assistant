using Eve.Domain.Planning;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Behaviour of the plan activity semantics helper.</summary>
/// <remarks>
/// <c>production_plans.product_type_id</c> stores a product id for manufacturing and a
/// blueprint id for everything else. The source-level guards cannot see this helper
/// being changed underneath them, so the behaviour is pinned here as well: an injected
/// "always true" once slipped past both architecture assertions.
/// </remarks>
public class PlanActivitySemanticsTests
{
    [Theory]
    [InlineData("manufacturing")]
    [InlineData("MANUFACTURING")]
    [InlineData(" Manufacturing ")]
    public void Manufacturing_stores_a_product_id(string activity)
    {
        Assert.True(PlanActivitySemantics.StoresProductTypeId(activity));
        Assert.True(PlanActivitySemantics.ConsumesMaterials(activity));
    }

    [Theory]
    [InlineData("invention")]
    [InlineData("copying")]
    [InlineData("research_material")]
    [InlineData("research_time")]
    [InlineData("")]
    [InlineData(null)]
    public void Other_activities_store_a_blueprint_id_and_consume_no_materials(string? activity)
    {
        Assert.False(PlanActivitySemantics.StoresProductTypeId(activity));
        Assert.False(PlanActivitySemantics.ConsumesMaterials(activity));
    }

    [Fact]
    public void An_unknown_activity_falls_to_the_safe_side()
    {
        // Assuming "product id" for an unknown activity finds nothing; resolving it as a
        // blueprint also covers the manufacturing case, so unknown must not claim product.
        Assert.False(PlanActivitySemantics.StoresProductTypeId("some_future_activity"));
    }
}