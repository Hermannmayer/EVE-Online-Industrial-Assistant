namespace Eve.Presentation.Tables;

/// <summary>
/// v1 三张主表的列定义——**全部照搬 v1 源码，不是估计值**。
/// </summary>
/// <remarks>
/// <para>迁移计划曾出现「蓝图表 13 还是 14 列」「计划表 19 还是 20 列」的争议。
/// 去读 v1 源码后结论明确：三张表的列都在代码里写死，逐条可数。
/// </para>
/// <list type="table">
/// <item><description>库存表 <c>InvTableModel._HEADERS</c> — 10 列</description></item>
/// <item><description>蓝图表 <c>BlueprintTableModel._HEADERS</c> — 14 列</description></item>
/// <item><description>计划表 <c>plan_table_constants.py</c> 的 <c>NUM_COLUMNS</c> — 20 列</description></item>
/// </list>
/// <para>
/// 这些是**界面展示列**，与数据库表的物理列数无关（<c>production_plans</c> 有 49 个物理列，
/// 界面只展示 20 个）。此前争议的根因就是把两者混为一谈。
/// </para>
/// </remarks>
public static class V1TableColumns
{
    /// <summary>库存表的列定义，来自 v1 <c>ui_qml/models/inventory_helpers.py::InvTableModel._HEADERS</c>。</summary>
    public static readonly IReadOnlyList<string> Inventory =
    [
        "图标", "名称", "库存数量", "单个成本记录", "规划占用",
        "规划剩余", "缺口", "占用资金", "按卖单总价值", "估值可信",
    ];

    /// <summary>蓝图表 14 列，来自 v1 <c>BlueprintTableModel._HEADERS</c>。</summary>
    /// <remarks>当年文档里写「13 列」是漏数了「图标」或「蓝图成本」，源码是 14。</remarks>
    public static readonly IReadOnlyList<string> Blueprint =
    [
        "图标", "名称", "类型", "材料等级", "时间等级", "产物名称", "制造时间",
        "流程数量", "材料成本", "销售收入", "每流程利润", "利润率", "状态", "蓝图成本",
    ];

    /// <summary>计划表 20 列的表头，来自 v1 <c>plan_table_constants.py</c> 的 20 个 <c>COL_*</c> 常量。</summary>
    public static readonly IReadOnlyList<string> ProductionPlan =
    [
        "备料", "类别", "图标", "产品", "备注", "分组", "层级", "状态", "人物", "轮数",
        "蓝图", "耗时", "日产", "设施", "产出", "成本", "自制成本", "利润", "市场利润率", "个人利润率",
    ];

    /// <summary>核对用：库存表应有多少列。</summary>
    public const int InventoryCount = 10;

    /// <summary>核对用：蓝图表应有多少列。</summary>
    public const int BlueprintCount = 14;

    /// <summary>核对用：计划表应有多少列。</summary>
    public const int ProductionPlanCount = 20;
}
