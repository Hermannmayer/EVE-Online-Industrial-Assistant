using Eve.Presentation.Tables;
using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>
/// 表列定义的护栏：列数一旦与 v1 不一致，测试立刻失败。
/// </summary>
/// <remarks>
/// 这些数字曾经在文档里被写错（蓝图表写成 13 列、计划表在 19/20 之间反复）。
/// 把它们写成断言，是防止后人再凭印象改数字的最省事的办法。
/// 数据来源是 v1 源码：InvTableModel._HEADERS / BlueprintTableModel._HEADERS /
/// plan_table_constants.py 的 NUM_COLUMNS。
/// </remarks>
public class TableColumnParityTests
{
    /// <summary>库存表 10 列。</summary>
    [Fact]
    public void Inventory_table_has_ten_columns()
    {
        Assert.Equal(V1TableColumns.InventoryCount, V1TableColumns.Inventory.Count);
        Assert.Equal(V1TableColumns.InventoryCount, 10);
        Assert.Equal("图标", V1TableColumns.Inventory[0]);
        Assert.Equal("估值可信", V1TableColumns.Inventory[^1]);
    }

    /// <summary>蓝图表 14 列（文档曾误写 13）。</summary>
    [Fact]
    public void Blueprint_table_has_fourteen_columns()
    {
        Assert.Equal(V1TableColumns.BlueprintCount, V1TableColumns.Blueprint.Count);
        Assert.Equal(V1TableColumns.BlueprintCount, 14);
        Assert.Equal("图标", V1TableColumns.Blueprint[0]);
        Assert.Equal("蓝图成本", V1TableColumns.Blueprint[^1]);
    }

    /// <summary>计划表 20 列（文档曾在 19/20 之间反复）。</summary>
    [Fact]
    public void Production_plan_table_has_twenty_columns()
    {
        Assert.Equal(V1TableColumns.ProductionPlanCount, V1TableColumns.ProductionPlan.Count);
        Assert.Equal(V1TableColumns.ProductionPlanCount, 20);
        Assert.Equal("备料", V1TableColumns.ProductionPlan[0]);
        Assert.Equal("个人利润率", V1TableColumns.ProductionPlan[^1]);
    }

    /// <summary>计划表视图里那 20 列的键定义必须与表头数组一一对应。</summary>
    [Fact]
    public void Production_plan_column_keys_match_headers()
    {
        var keys = Eve.Presentation.Plans.PlanTableColumns.All;
        Assert.Equal(V1TableColumns.ProductionPlanCount, keys.Count);

        for (var i = 0; i < keys.Count; i++)
        {
            Assert.Equal(
                V1TableColumns.ProductionPlan[i],
                Eve.Presentation.Plans.PlanTableColumns.HeaderFor(keys[i]));
        }
    }
}
