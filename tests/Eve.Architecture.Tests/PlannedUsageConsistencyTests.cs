using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>Guards the id semantics of the two plan-driven aggregates.</summary>
/// <remarks>
/// <para>
/// <c>production_plans.product_type_id</c> holds **different things per activity**, which
/// is the trap this file exists for:
/// </para>
/// <list type="bullet">
/// <item><description>a <c>manufacturing</c> plan stores the **product** id
/// (26428, whose blueprint is 26429);</description></item>
/// <item><description>an <c>invention</c> plan stores the **blueprint** id
/// (26389, whose product is 26388).</description></item>
/// </list>
/// <para>
/// Reading the column as one or the other silently drops half the plans. That is what
/// happened: planned usage resolved it as a blueprint id and reported zero reserved
/// materials, while procurement resolved it as a product id and listed 16 lines.
/// Neither threw; both returned plausible numbers.
/// </para>
/// </remarks>
public class PlannedUsageConsistencyTests
{
    private static string Root()
    {
        var current = new DirectoryInfo(AppContext.BaseDirectory);
        while (current is not null)
        {
            if (File.Exists(Path.Combine(current.FullName, "EveMerchant.sln")))
            {
                return current.FullName;
            }

            current = current.Parent;
        }

        throw new InvalidOperationException("找不到仓库根目录");
    }

    private static string Read(string name)
        => File.ReadAllText(Path.Combine(Root(), "src", "Eve.Infrastructure", "Queries", name));

    [Fact]
    public void Planned_usage_resolves_a_product_to_its_blueprint()
    {
        var source = Read("SqlitePlannedUsageQuery.cs");

        // A manufacturing plan carries the product id, so the recipe lookup must go
        // through blueprint_products rather than reading materials by the id directly.
        Assert.Contains("p.product_type_id = $product", source, StringComparison.Ordinal);
        Assert.Contains("bm.blueprint_type_id = p.blueprint_type_id", source, StringComparison.Ordinal);
    }

    [Fact]
    public void Planned_usage_skips_non_manufacturing_plans()
    {
        var source = Read("SqlitePlannedUsageQuery.cs");

        // An invention plan carries a blueprint id and consumes no materials at all.
        // Without this guard the product-side join returns nothing for it, which looks
        // correct but leaves the reason implicit -- and would misfire the day the id
        // semantics change.
        Assert.Contains("\"manufacturing\"", source, StringComparison.Ordinal);
        Assert.Contains("plan.Activity", source, StringComparison.Ordinal);
    }

    [Fact]
    public void Both_aggregates_read_materials_through_the_product_side()
    {
        foreach (var name in new[] { "SqlitePlannedUsageQuery.cs", "SqliteProcurementQuery.cs" })
        {
            var source = Read(name);

            Assert.Contains("production_plans", source, StringComparison.Ordinal);
            Assert.Contains("p.product_type_id = $", source, StringComparison.Ordinal);
        }
    }
}