using System.Globalization;
using Eve.Presentation.Dialogs;

namespace Eve.Presentation.Plans;

/// <summary>Builds the cost-breakdown table for one plan.</summary>
/// <remarks>
/// <para>
/// Shown through <see cref="SummaryGridViewModel"/>, the shared read-only table dialog: the
/// numbers already exist on the plan row, so a dedicated window would be a second layout of
/// data that is already computed. That reuse is the point of building the generic dialogs
/// first.
/// </para>
/// <para>
/// What this does <b>not</b> show is a per-material tree. That needs the blueprint's material
/// list joined to prices and the hangar's multipliers, which is a different query with its own
/// failure modes; inventing an approximation here would produce numbers that disagree with
/// the plan page.
/// </para>
/// </remarks>
public static class PlanCostBreakdown
{
    /// <summary>Build the table.</summary>
    /// <param name="row">The plan row.</param>
    /// <returns>A two-column model ready for the dialog.</returns>
    public static SummaryGridViewModel Build(PlanRowViewModel row)
    {
        ArgumentNullException.ThrowIfNull(row);

        var rows = new List<IReadOnlyList<string>>
        {
            Line("产品", row.ProductName),
            Line("活动", row.Activity),
            Line("状态", row.Status),
            Line("作业数 × 并行", $"{row.Runs} × {row.Parallels}"),
            Line("总产出", row.OutputText),
            Line("ME / TE", $"{row.MeLevel} / {row.TeLevel}"),
            Line("设施", row.FacilityText),
            Line("人物", row.CharacterText),
            Line("材料成本", row.CostText),
            Line("利润", row.ProfitText),
            Line("市场利润率", row.MarketMarginText),
            Line("个人利润率", row.PersonalMarginText),
            Line("ISK / 小时", row.IskPerHourText),
            Line("日产量", row.OutputRateText),
            Line("单次耗时", row.TimeText),
            Line("备料", row.MaterialsReady ? "已勾选" : "未勾选"),
            Line("备注", row.NotesText),
            Line("创建时间", row.CreatedAtText),
        };

        return new SummaryGridViewModel(
            $"成本核算 · {row.ProductName}",
            ["项目", "数值"],
            rows,
            "本页数字直接取自计划行，与计划表显示的是同一份计算结果。");
    }

    private static IReadOnlyList<string> Line(string label, string? value) =>
        [label, string.IsNullOrWhiteSpace(value) ? "—" : value];

    private static string Isk(double value) =>
        value.ToString("N0", CultureInfo.CurrentCulture) + " ISK";
}
