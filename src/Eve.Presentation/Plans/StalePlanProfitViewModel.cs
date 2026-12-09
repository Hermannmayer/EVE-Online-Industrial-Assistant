using System.Globalization;
using Eve.Application.Queries;

namespace Eve.Presentation.Plans;

/// <summary>One row of the stale-profit banner.</summary>
/// <param name="source">Source row.</param>
public sealed class StalePlanProfitViewModel(StalePlanProfit source) : ViewModelBase
{
    /// <summary>Plan id.</summary>
    public long PlanId => source.PlanId;

    /// <summary>Product name.</summary>
    public string ProductName => source.ProductName;

    /// <summary>Profit stored when the plan was last calculated.</summary>
    public string StoredText => source.StoredProfit.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Profit implied by today's price.</summary>
    public string CurrentText => source.CurrentProfit is null
        ? "无现价"
        : source.CurrentProfit.Value.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Signed drift percent, or a dash when it cannot be computed.</summary>
    public string DriftText => source.DriftPercent is null
        ? "—"
        : source.DriftPercent.Value.ToString("+0;-0;0", CultureInfo.InvariantCulture) + "%";

    /// <summary>Numeric drift for ordering and colouring.</summary>
    public double DriftValue => source.DriftPercent ?? 0;

    /// <summary>Plain-language verdict.</summary>
    /// <remarks>
    /// Says whether the change flips the plan from profitable to loss-making, because
    /// that is the case where acting on the stored number actually costs money.
    /// When the plan cannot be repriced, the reason is shown instead of a generic
    /// "no price": an invention plan has no single sell price at all, and telling the
    /// user to check the market would send them looking for something that is not missing.
    /// </remarks>
    public string Verdict => source.CurrentProfit switch
    {
        null => source.Reason ?? "缺少当前市价，无法判断",
        < 0 when source.StoredProfit >= 0 => "计划时盈利，现已转为亏损",
        < 0 => "仍为亏损",
        _ when source.Profitless() => "仍为盈利，但已大幅缩水",
        _ => "仍为盈利",
    };

    /// <summary>Whether the banner should colour this row as dangerous.</summary>
    public bool IsDangerous => source.CurrentProfit is < 0 && source.StoredProfit >= 0;
}

/// <summary>Helpers on the source record.</summary>
internal static class StalePlanProfitExtensions
{
    /// <summary>Whether current profit fell below a quarter of the stored value.</summary>
    /// <param name="value">Source row.</param>
    /// <returns>True when the drop is severe but still positive.</returns>
    public static bool Profitless(this StalePlanProfit value)
        => value.CurrentProfit is not null && value.StoredProfit > 0
            && value.CurrentProfit.Value < value.StoredProfit * 0.25;
}