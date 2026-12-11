using Eve.Presentation.Tables;
using Xunit;

namespace Eve.Architecture.Tests;

public sealed class TableSortAndSelectionTests
{
    private sealed record Row(int Id, string Name, double? Price);

    [Fact]
    public void ToggleSort_numeric_first_desc_sorts_numeric_descending_and_text_ascending()
    {
        var numFirst = TableSortState.ToggleSort(null, "price", isNumeric: true, numericFirstDesc: true);
        Assert.Equal("price", numFirst.ColumnKey);
        Assert.Equal(TableSortDirection.Descending, numFirst.Direction);

        var numSecond = TableSortState.ToggleSort(numFirst, "price", isNumeric: true, numericFirstDesc: true);
        Assert.Equal(TableSortDirection.Ascending, numSecond.Direction);

        var textFirst = TableSortState.ToggleSort(numSecond, "name", isNumeric: false, numericFirstDesc: true);
        Assert.Equal("name", textFirst.ColumnKey);
        Assert.Equal(TableSortDirection.Ascending, textFirst.Direction);
    }

    [Fact]
    public void SortWithNullsLast_keeps_nulls_and_nans_at_bottom_in_both_directions()
    {
        var rows = new[]
        {
            new Row(1, "A", null),
            new Row(2, "B", 10.0),
            new Row(3, "C", double.NaN),
            new Row(4, "D", -5.0),
            new Row(5, "E", 30.0),
        };

        var asc = TableSortState.SortWithNullsLast(rows, r => r.Price, descending: false);
        Assert.Equal([4, 2, 5, 1, 3], asc.Select(r => r.Id).ToArray());

        var desc = TableSortState.SortWithNullsLast(rows, r => r.Price, descending: true);
        Assert.Equal([5, 2, 4, 1, 3], desc.Select(r => r.Id).ToArray());
    }

    [Fact]
    public void TableSelection_supports_ctrl_shift_anchor_right_click_protection_and_reset_restore()
    {
        var orderedKeys = new[] { 10, 20, 30, 40, 50 };
        var sel = new TableSelection<int>();

        // Plain click sets anchor
        sel.ClickRow(20, ctrl: false, shift: false, orderedKeys);
        Assert.Equal([20], sel.Keys);
        Assert.Equal(20, sel.AnchorKey);

        // Shift click selects range [20..40] and preserves anchor=20
        sel.ClickRow(40, ctrl: false, shift: true, orderedKeys);
        Assert.Equal([20, 30, 40], sel.Keys);
        Assert.Equal(20, sel.AnchorKey);

        // Right-click on already-selected row preserves multi-selection
        sel.RightClickRow(30);
        Assert.Equal([20, 30, 40], sel.Keys);

        // Ctrl click toggles row 30 off and moves anchor to 30
        sel.ClickRow(30, ctrl: true, shift: false, orderedKeys);
        Assert.Equal([20, 40], sel.Keys);
        Assert.Equal(30, sel.AnchorKey);

        // PreserveSelectionByKey after reorder & partial removal (20 removed, 40 remains)
        var newRows = new[]
        {
            new Row(50, "E", 5),
            new Row(40, "D", 4),
            new Row(10, "A", 1),
        };
        var matched = sel.PreserveSelectionByKey(newRows, r => r.Id);
        Assert.Equal([40], matched.Select(r => r.Id).ToArray());
        Assert.Equal([40], sel.Keys);

        // Right-click on unselected row switches to single selection
        sel.RightClickRow(10);
        Assert.Equal([10], sel.Keys);
    }
}
