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

    /// <summary>计划表 20 列的表头，逐字来自 v1 <c>ui_qml/models/industry_models.py</c> 的 <c>_HEADERS</c>。</summary>
    /// <remarks>
    /// <para>
    /// **这里曾经整表抄错，而且被测试锁死了。** 之前写的是「备料/分组/层级/轮数/耗时/日产/
    /// 产出/自制成本/市场利润率/个人利润率」，20 列里有 10 个与 v1 不符。
    /// 根因是查错了源文件：<c>plan_table_constants.py</c> 只定义 <c>COL_*</c> **列索引常量**、
    /// 不含任何表头文字；真正的表头在 <c>industry_models.py</c> 的 <c>_HEADERS</c> 里。
    /// </para>
    /// <para>
    /// 最要命的是第 16 列「自制成本/件」—— v1 源码专门注释「与 15 口径不同，名字必须带 /件」：
    /// 第 15 列「成本」是材料成本**总额**，第 16 列是「料+作业费+研究费 ÷ 单轮产出」的**单件**价，
    /// 两个口径不同的数并排显示，去掉「/件」会让用户把单件价当总额看。
    /// </para>
    /// <para>
    /// **为什么之前没被发现**：<c>TableColumnParityTests</c> 拿本数组当基线比对视图，
    /// 而基线本身就是错的 —— 错的地方互相印证，测试永远是绿的。
    /// 这类「基线错误被测试固化」比单点写错危险得多，它会阻止后人改对。
    /// </para>
    /// </remarks>
    public static readonly IReadOnlyList<string> ProductionPlan =
    [
        "☐", "类别", "图标", "产品", "备注", "组号", "子级", "状态", "人物", "流程",
        "蓝图", "时长", "产能", "设施", "输出", "成本", "自制成本/件", "利润", "市场利润率%", "个人利润率%",
    ];

    /// <summary>核对用：库存表应有多少列。</summary>
    public const int InventoryCount = 10;

    /// <summary>核对用：蓝图表应有多少列。</summary>
    public const int BlueprintCount = 14;

    /// <summary>核对用：计划表应有多少列。</summary>
    public const int ProductionPlanCount = 20;
}
