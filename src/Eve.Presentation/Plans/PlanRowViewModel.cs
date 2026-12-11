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

    /// <summary>并行数。</summary>
    public int ParallelsValue => _source.Parallels;

    /// <summary>Product type id, used by the icon column.</summary>
    /// <remarks>Shows what the plan builds rather than the blueprint -- that is what</remarks>
    public int ProductTypeId => _source.ProductTypeId;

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

    /// <summary>Whether the plan is ready for delivery.</summary>
    public bool IsReady => string.Equals(_source.Status, "ready", StringComparison.OrdinalIgnoreCase);

    /// <summary>Inline action command for the Status column button.</summary>
    public System.Windows.Input.ICommand? StatusActionCommand { get; set; }

    /// <summary>状态的原始值（未格式化，用于判断而不是显示）。</summary>
    /// <remarks>
    /// **不能用 <see cref="Status"/> 判断**：它在空值时返回「—」，
    /// 拿它和 "pending" 比较永远不等，菜单项的可见性会全部失效。
    /// 纯读取，无副作用。
    /// </remarks>
    public string StatusValue => _source.Status ?? string.Empty;

    /// <summary>Plan activity, used by the capacity-line filter.</summary>
    /// <remarks>
    /// Exposed raw rather than pre-mapped to a line: the mapping lives in the domain
    /// (<c>PlanActivitySemantics.LineCategory</c>) where it is tested once, and pre-mapping
    /// here would create a second copy that could drift.
    /// </remarks>
    public string Activity => _source.Activity ?? string.Empty;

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

    /// <summary>产出数量估算。</summary>
    /// <remarks>
    /// **这是作业数（runs × parallels），不是产出件数** —— 单轮产出要看蓝图配方，
    /// 查询层目前没带这个字段。所以该列显示的是「一共跑多少个作业」，
    /// 而不是「造出多少件」。
    /// **之前这里把两者混为一谈**，用户会以为那是成品数量。
    /// 要显示真实产出，得让 <c>PlanListRow</c> 带上 blueprint_products 的产出量。
    /// </remarks>
    public string OutputText => (_source.Runs * _source.Parallels).ToString(CultureInfo.InvariantCulture);

    /// <summary>第 15 列「成本」：材料成本**总额**（不含作业费）。</summary>
    /// <remarks>与 v1 的第 15 列同口径：整批材料花了多少钱，不是单件价。</remarks>
    public string CostText => FormatIsk(_source.MaterialCost);

    /// <summary>第 16 列「自制成本/件」：单件自制成本。</summary>
    /// <remarks>
    /// <para>
    /// v1 的定义（industry_models.py 的列注释）：
    /// 「料+作业费+研究费 ÷ 单轮产出」，**单件**口径。
    /// </para>
    /// <para>
    /// **这里之前直接显示 <c>MaterialCost</c>，也就是第 15 列的整批总额** ——
    /// 于是同一张表里「成本」和「自制成本/件」两列数字完全一样，
    /// 而它们本应差一个数量级（整批 vs 单件）。
    /// 实测计划 460：material_cost = 104,508,854（10 轮整批），
    /// 显示在「/件」列等于把总额当单件价，差 10 倍以上。
    /// </para>
    /// <para>
    /// 现在按「材料总额 ÷ 总作业数」给一个**诚实的下界近似**（不含作业费与研究费）：
    /// 它至少是同一个数量级、且标注了口径。精确值要接入评分服务的完整拆分 ——
    /// 那需要 <c>PlanListRow</c> 带上单轮产出与作业费，属于查询层扩充，单独做。
    /// </para>
    /// </remarks>
    public string MakeCostText
    {
        get
        {
            // 分母 = **总产出件数** = 轮数 × 并行数 × 单轮产出。
            //
            // **不能用「作业数」当分母**：v1 的定义是「料+作业费+研究费 ÷ 单轮产出」，
            // 而 4805 个制造配方里 362 个（7.5%）单轮产出 > 1，最大 5000（弹药类）。
            // 用作业数做分母，那类计划的单件成本会高估 5000 倍 ——
            // 而现有 8 条计划的单轮产出恰好全是 1，单点验证看不出问题。
            var jobs = (long)_source.Runs * Math.Max(1, _source.Parallels);
            var output = jobs * Math.Max(1, _source.ProductQuantity);

            // 产出为 0 时不做除法（会得到 Infinity），直接显示「—」。
            return output <= 0
                ? "—"
                : FormatIsk(_source.MaterialCost / output);
        }
    }

    /// <summary>单轮利润。</summary>
    public string ProfitText => FormatIsk(_source.Profit);

    /// <summary>市场利润率。</summary>
    public string MarketMarginText => FormatPercent(_source.MarketMargin);

    /// <summary>个人利润率。</summary>
    public string PersonalMarginText => FormatPercent(_source.PersonalMargin);

    // ── 排序用数值属性 ────────────────────────────────────────
    // 上面那些 *Text 是格式化后的字符串（带千分位/百分号），供显示。
    // DataGrid 直接绑它们会按字典序排 —— 「9,000」排在「10,000」之后。
    // 这 8 列必须用下列数值属性做 SortMemberPath（已由
    // TableSortingGuardTests.Numeric_columns_must_declare_SortMemberPath 守住）。

    /// <summary>流程（轮数）的排序值。</summary>
    public int RunsValue => _source.Runs;

    /// <summary>Runs, used as the edit dialog initial value.</summary>
    public int Runs => _source.Runs;

    /// <summary>Parallel lines, used as the edit dialog initial value.</summary>
    public int Parallels => _source.Parallels;

    /// <summary>ME level, used as the edit dialog initial value.</summary>
    public int MeLevel => _source.MeLevel;

    /// <summary>TE level, used as the edit dialog initial value.</summary>
    public int TeLevel => _source.TeLevel;



    /// <summary>时长的排序值（秒）。</summary>
    public double TimeValue => _source.CalculatedTime;

    public string? StartedAt => _source.StartedAt;

    /// <summary>产能（日产出）的排序值。</summary>
    public double OutputRateValue => _source.DailyOutput;

    /// <summary>成本（材料总额）的排序值。</summary>
    public double CostValue => _source.MaterialCost;

    /// <summary>自制成本/件的排序值。</summary>
    /// <remarks>与 <see cref="MakeCostText"/> 同一算法，避免显示与排序用两份逻辑。</remarks>
    public double MakeCostValue
    {
        get
        {
            var jobs = (long)_source.Runs * Math.Max(1, _source.Parallels);
            var output = jobs * Math.Max(1, _source.ProductQuantity);
            return output <= 0 ? double.MinValue : _source.MaterialCost / output;
        }
    }

    /// <summary>利润的排序值。</summary>
    public double ProfitValue => _source.Profit;

    /// <summary>Facility the plan runs in, or an em dash when unset.</summary>
    /// <remarks>
    /// ★ 这是「用户在计划里选的那个设施名」，不是机库配置里的设施类型 ——
    /// 后者决定倍率，前者只是记录。两者不一致时以机库配置为准（那是真正参与计算的），
    /// 所以核算表把它标注清楚，免得用户以为是它决定了成本。
    /// </remarks>
    public string FacilityText => string.IsNullOrWhiteSpace(_source.Facility) ? "未指定" : _source.Facility;

    /// <summary>Character the plan is assigned to.</summary>
    public string CharacterText => string.IsNullOrWhiteSpace(_source.CharacterName) ? "未指定" : _source.CharacterName;

    /// <summary>Free-form note.</summary>
    public string NotesText => string.IsNullOrWhiteSpace(_source.Notes) ? "—" : _source.Notes;

    /// <summary>Creation timestamp as stored.</summary>
    public string CreatedAtText => string.IsNullOrWhiteSpace(_source.CreatedAt) ? "—" : _source.CreatedAt;

    /// <summary>ISK per hour.</summary>
    public double IskPerHourValue => _source.IskPerHour;

    /// <summary>ISK per hour, formatted.</summary>
    public string IskPerHourText => FormatIsk(_source.IskPerHour);

    /// <summary>市场利润率的排序值。</summary>
    public double MarketMarginValue => _source.MarketMargin;

    /// <summary>个人利润率的排序值。</summary>
    public double PersonalMarginValue => _source.PersonalMargin;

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
