namespace Eve.Presentation.Plans;

/// <summary>
/// 生产计划表的 20 列定义——**列的顺序与键名直接照搬 v1 的 <c>plan_table_constants.py</c>**。
/// </summary>
/// <remarks>
/// <para>
/// 迁移计划里曾争论「计划表 19 还是 20 列」。答案是 **20**：v1 的
/// <c>NUM_COLUMNS = 20</c>，COL_CHECKBOX…COL_PERSONAL_MARGIN 共 20 个索引常量。
/// 数据库表本身有 49 列，但界面从不展示全部——「表列数」与「界面列数」是两回事。
/// </para>
/// <para>
/// 键名用 v1 常量名的下划线小写形式，便于对照；显示顺序即本数组顺序。
/// </para>
/// </remarks>
public static class PlanTableColumns
{
    /// <summary>列总数（与 v1 的 NUM_COLUMNS 一致）。</summary>
    public const int Count = 20;

    /// <summary>备料勾选列：点一下就切换「材料是否已备齐」。</summary>
    public const string Checkbox = "checkbox";

    /// <summary>类别列：物品分类图标。</summary>
    public const string Category = "category";

    /// <summary>图标列。</summary>
    public const string Icon = "icon";

    /// <summary>产品列：物品名，可折叠展开子项。**该列拉伸吃满剩余宽度**。</summary>
    public const string Product = "product";

    /// <summary>备注列，可行内编辑。</summary>
    public const string Notes = "notes";

    /// <summary>分组号。</summary>
    public const string Group = "group";

    /// <summary>子项层级：0 = 母项，> 0 = 拆解出的子项。</summary>
    public const string ChildLevel = "child_level";

    /// <summary>状态列。</summary>
    public const string Status = "status";

    /// <summary>执行人物列，可行内编辑。</summary>
    public const string CharacterName = "char_name";

    /// <summary>轮数列，可行内编辑。</summary>
    public const string Runs = "runs";

    /// <summary>蓝图列：蓝图名 / 已绑定蓝图，可点开绑定。</summary>
    public const string Blueprint = "blueprint";

    /// <summary>耗时列。</summary>
    public const string Time = "time";

    /// <summary>产出速率（每天产出多少件）。</summary>
    public const string OutputRate = "output_rate";

    /// <summary>设施列，可行内编辑。</summary>
    public const string Facility = "facility";

    /// <summary>产出数量列。</summary>
    public const string Output = "output";

    /// <summary>含市场费用的单件成本（历史口径）。</summary>
    public const string Cost = "cost";

    /// <summary>个人口径的单件自制成本（料 + 作业费 + 研究费，不含卖出费用）。</summary>
    public const string MakeCost = "make_cost";

    /// <summary>单轮利润。</summary>
    public const string Profit = "profit";

    /// <summary>市场利润率。
    /// </summary>
    /// <remarks>与 <see cref="PersonalMargin"/> 并存：前者含卖出费用，后者按自制成本算。</remarks>
    public const string MarketMargin = "market_margin";

    /// <summary>个人利润率。</summary>
    public const string PersonalMargin = "personal_margin";

    /// <summary>全部列的键名，顺序即显示顺序。</summary>
    public static readonly IReadOnlyList<string> All =
    [
        Checkbox, Category, Icon, Product, Notes, Group, ChildLevel, Status, CharacterName, Runs,
        Blueprint, Time, OutputRate, Facility, Output, Cost, MakeCost, Profit, MarketMargin, PersonalMargin,
    ];

    /// <summary>列的表头文字。</summary>
    /// <param name="columnKey">列键名。</param>
    /// <returns>中文表头；未知键返回空串。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string HeaderFor(string columnKey) => columnKey switch
    {
        Checkbox => "☐",
        Category => "类别",
        Icon => "图标",
        Product => "产品",
        Notes => "备注",
        Group => "组号",
        ChildLevel => "子级",
        Status => "状态",
        CharacterName => "人物",
        Runs => "流程",
        Blueprint => "蓝图",
        Time => "时长",
        OutputRate => "产能",
        Facility => "设施",
        Output => "输出",
        Cost => "成本",
        MakeCost => "自制成本/件",
        Profit => "利润",
        MarketMargin => "市场利润率%",
        PersonalMargin => "个人利润率%",
        _ => string.Empty,
    };

    /// <summary>哪些列可行内编辑（对应 v1 的内联编辑落库字段）。</summary>
    /// <remarks>备注 / 人物 / 设施 / 轮数 是 v1 明确支持行内编辑的四类。</remarks>
    public static readonly IReadOnlySet<string> Editable = new HashSet<string>(StringComparer.Ordinal)
    {
        Notes, CharacterName, Facility, Runs,
    };
}
