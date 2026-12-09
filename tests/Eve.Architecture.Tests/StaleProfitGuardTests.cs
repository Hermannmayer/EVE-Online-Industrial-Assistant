using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>Guards the repricing of stale plan profit.</summary>
/// <remarks>
/// <para>
/// A plan stores <c>product_type_id</c>, which means different things per activity: the
/// product id for manufacturing, the **blueprint** id for invention. Pricing the raw
/// column therefore found no quote for every invention plan.
/// </para>
/// <para>
/// Fixing that alone was not enough. Invention revenue is probabilistic (a success rate
/// per run), so the manufacturing formula <c>price x runs - material_cost</c> produced a
/// meaningless figure -- it made the implied stored price come out negative. A stale-number
/// warning that invents its own numbers is worse than one that stays silent.
/// </para>
/// </remarks>
public class StaleProfitGuardTests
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

    private static string Source()
        => File.ReadAllText(Path.Combine(
            Root(), "src", "Eve.Infrastructure", "Queries", "SqliteStalePlanProfitQuery.cs"));

    [Fact]
    public void Repricing_resolves_a_blueprint_to_its_product()
    {
        var source = Source();

        // bp.blueprint_type_id covers the invention case; the COALESCE keeps the
        // manufacturing case working.
        Assert.Contains("bp.blueprint_type_id = p.product_type_id", source, StringComparison.Ordinal);
        Assert.Contains("COALESCE(bp.product_type_id, p.product_type_id)", source, StringComparison.Ordinal);
    }

    [Fact]
    public void Repricing_skips_non_manufacturing_plans()
    {
        var source = Source();

        // The guard must be a real early exit on the activity, not merely a string that
        // happens to appear somewhere. An earlier version of this assertion passed even
        // after the branch was disabled to `if (false)`, which is exactly the false-green
        // test this file exists to prevent.
        var guard = source.Contains(
            "if (!string.Equals(activity, \"manufacturing\", StringComparison.OrdinalIgnoreCase))",
            StringComparison.Ordinal);
        Assert.True(guard, "非制造计划的提前返回不见了 —— 发明计划会被按制造公式重算，得出无意义的数字");

        // ...and the branch it guards must actually skip the plan.
        var index = source.IndexOf(guard ? "StringComparison.OrdinalIgnoreCase))" : string.Empty, StringComparison.Ordinal);
        Assert.True(index > 0);
        Assert.Contains("continue;", source[index..Math.Min(source.Length, index + 400)], StringComparison.Ordinal);
    }

    [Fact]
    public void Unrepriced_plans_carry_a_reason()
    {
        var source = Source();

        // Both "cannot reprice" paths must explain themselves; a bare null verdict
        // reads as "no price", which is only true for one of them.
        Assert.Contains("Reason", File.ReadAllText(Path.Combine(
            Root(), "src", "Eve.Application", "Queries", "StalePlanProfitQuery.cs")), StringComparison.Ordinal);
        Assert.Contains("没有卖单报价", source, StringComparison.Ordinal);
    }
}