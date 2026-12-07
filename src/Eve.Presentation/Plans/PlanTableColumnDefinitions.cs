using Eve.Presentation.Tables;

namespace Eve.Presentation.Plans;

/// <summary>把 <see cref="PlanTableColumns"/> 的键名转成 <see cref="TableState"/> 需要的列定义。</summary>
/// <remarks>
/// <para>
/// 默认宽度的来源是**视图里原本写死的值**，抽到这里集中管理：
/// 宽度散落在 XAML 里就没法被 <see cref="TableState"/> 记住用户拖动的结果。
/// </para>
/// <para>
/// 这 20 个数字不是随便定的 —— 每个都要容得下它自己的表头文字（F95 的教训：
/// 列宽不够时 Fluent 列头会把「材料等级」裁成「材料等」）。
/// </para>
/// </remarks>
public static class PlanTableColumnDefinitions
{
    /// <summary>默认列宽，键为列主键。</summary>
    /// <remarks>与 <see cref="PlanTableColumns.All"/> 一一对应；新增列时必须同时加进这里。</remarks>
    private static readonly Dictionary<string, double> DefaultWidths = new(StringComparer.Ordinal)
    {
        [PlanTableColumns.Checkbox] = 50,
        [PlanTableColumns.Category] = 50,
        [PlanTableColumns.Icon] = 50,
        [PlanTableColumns.Product] = 240,
        [PlanTableColumns.Notes] = 130,
        [PlanTableColumns.Group] = 55,
        [PlanTableColumns.ChildLevel] = 55,
        [PlanTableColumns.Status] = 80,
        [PlanTableColumns.CharacterName] = 120,
        [PlanTableColumns.Runs] = 65,
        [PlanTableColumns.Blueprint] = 90,
        [PlanTableColumns.Time] = 110,
        [PlanTableColumns.OutputRate] = 70,
        [PlanTableColumns.Facility] = 110,
        [PlanTableColumns.Output] = 70,
        [PlanTableColumns.Cost] = 100,
        [PlanTableColumns.MakeCost] = 100,
        [PlanTableColumns.Profit] = 100,
        [PlanTableColumns.MarketMargin] = 95,
        [PlanTableColumns.PersonalMargin] = 95,
    };

    /// <summary>生成 20 条列定义，顺序即 v1 的显示顺序。</summary>
    /// <returns>列定义序列。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static IReadOnlyList<TableColumnDefinition> Build()
        => [.. PlanTableColumns.All.Select(key => new TableColumnDefinition(
            key,
            PlanTableColumns.HeaderFor(key),
            DefaultWidths.TryGetValue(key, out var width) ? width : 100))];
}
