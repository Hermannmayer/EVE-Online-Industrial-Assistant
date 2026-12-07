using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using Eve.Application.Queries;

namespace Eve.Presentation.Plans;

/// <summary>计划表的一行：把 <see cref="PlanListRow"/> 翻译成 20 列要显示的文本。</summary>
/// <remarks>
/// 缺值一律显示「—」而不是 0 / 空串：0 与「没有」在计划表里含义完全不同
/// （利润 0 是打平，缺价是算不出来）。
/// </remarks>
public sealed partial class PlanRowViewModel : ViewModelBase
{
    private readonly PlanListRow _source;

    /// <summary>从查询行构造。</summary>
    /// <param name="source">查询行。</param>
    public PlanRowViewModel(PlanListRow source)
    {
        ArgumentNullException.ThrowIfNull(source);
        _source = source;
    }

    /// <summary>计划 id。</summary>
    public long Id => _source.Id;

    /// <summary>备料勾选状态。</summary>
    public bool MaterialsReady => _source.MaterialsReady;

    /// <summary>类别列（暂无图标资源，先显示分类占位）。</summary>
    public static string CategoryText => "—";

    /// <summary>图标列（暂无图标资源）。</summary>
    public static string IconText => "—";

    /// <summary>产品名。</summary>
    public string ProductName => _source.ProductName ?? "(未命名)";

    /// <summary>备注（可行内编辑）。</summary>
    [ObservableProperty]
    public partial string Notes { get; set; } = string.Empty;

    /// <summary>分组号。</summary>
    public string GroupText => _source.GroupNumber.ToString(CultureInfo.InvariantCulture);

    /// <summary>子项层级。</summary>
    public string ChildLevelText => _source.SubLevel.ToString(CultureInfo.InvariantCulture);

    /// <summary>状态。</summary>
    public string Status => _source.Status ?? "—";

    /// <summary>执行人物（可行内编辑）。</summary>
    [ObservableProperty]
    public partial string CharacterName { get; set; } = string.Empty;

    /// <summary>轮数（可行内编辑）。</summary>
    [ObservableProperty]
    public partial string RunsText { get; set; } = string.Empty;

    /// <summary>蓝图列。</summary>
    public string BlueprintText => _source.BlueprintTypeId is null ? "未绑定" : _source.BlueprintTypeId.Value.ToString(CultureInfo.InvariantCulture);

    /// <summary>耗时（秒 → 人类可读）。</summary>
    public string TimeText => FormatDuration(_source.CalculatedTime);

    /// <summary>日产。</summary>
    public string OutputRateText => FormatNumber(_source.DailyOutput, "#,##0.##");

    /// <summary>设施（可行内编辑）。</summary>
    [ObservableProperty]
    public partial string Facility { get; set; } = string.Empty;

    /// <summary>产出数量估算（轮数 × 并行数 × 单轮产出未知时，显示轮数×并行数）。</summary>
    public string OutputText => (_source.Runs * _source.Parallels).ToString(CultureInfo.InvariantCulture);

    /// <summary>含市场费用的单件成本。</summary>
    public string CostText => FormatIsk(_source.MaterialCost);

    /// <summary>自制成本（用材料成本近似显示，精确拆分留给详情面板）。</summary>
    public string MakeCostText => FormatIsk(_source.MaterialCost);

    /// <summary>单轮利润。</summary>
    public string ProfitText => FormatIsk(_source.Profit);

    /// <summary>市场利润率。</summary>
    public string MarketMarginText => FormatPercent(_source.MarketMargin);

    /// <summary>个人利润率。</summary>
    public string PersonalMarginText => FormatPercent(_source.PersonalMargin);

    /// <summary>把数据库里的值装进可编辑字段（构造后调用一次，避免在构造函数里做格式转换）。</summary>
    /// <remarks>副作用：写入 Notes / CharacterName / Facility / RunsText。</remarks>
    public void LoadEditableFields()
    {
        Notes = _source.Notes ?? string.Empty;
        CharacterName = _source.CharacterName ?? string.Empty;
        Facility = _source.Facility ?? string.Empty;
        RunsText = _source.Runs.ToString(CultureInfo.InvariantCulture);
    }

    private static string FormatIsk(double value)
        => Math.Abs(value) < 0.005 ? "—" : value.ToString("#,##0", CultureInfo.InvariantCulture);

    private static string FormatPercent(double value)
        => Math.Abs(value) < 0.005 ? "—" : value.ToString("0.##", CultureInfo.InvariantCulture) + "%";

    private static string FormatNumber(double value, string format)
        => value is 0 ? "—" : value.ToString(format, CultureInfo.InvariantCulture);

    /// <summary>秒 → 「X天 Y小时」的紧凑形式。</summary>
    private static string FormatDuration(double seconds)
    {
        if (seconds <= 0)
        {
            return "—";
        }

        var totalMinutes = (long)Math.Round(seconds / 60.0);
        if (totalMinutes < 60)
        {
            return totalMinutes.ToString(CultureInfo.InvariantCulture) + " 分";
        }

        var hours = totalMinutes / 60;
        if (hours < 24)
        {
            return string.Create(CultureInfo.InvariantCulture, $"{hours} 小时 {totalMinutes % 60} 分");
        }

        return string.Create(CultureInfo.InvariantCulture, $"{hours / 24} 天 {hours % 24} 小时");
    }
}
