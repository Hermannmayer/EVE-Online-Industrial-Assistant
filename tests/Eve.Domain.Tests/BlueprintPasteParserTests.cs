using Eve.Domain.Blueprints;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Blueprint paste parser tests.</summary>
/// <remarks>
/// The clipboard format comes from the game's "select all, copy" output. The awkward
/// cases are originals (runs = -1), the trailing asterisk, and non-blueprint rows that
/// get copied along with the hangar contents.
/// </remarks>
public class BlueprintPasteParserTests
{
    [Fact]
    public void A_blueprint_copy_row_is_parsed()
    {
        var result = BlueprintPasteParser.Parse("X射线晶体蓝图 L\t10\t20\t5\t拷贝");

        var row = Assert.Single(result.Rows);
        Assert.Equal("X射线晶体蓝图 L", row.Name);
        Assert.Equal(10, row.MaterialEfficiency);
        Assert.Equal(20, row.TimeEfficiency);
        Assert.Equal(5, row.Runs);
        Assert.False(row.IsBpo);
    }

    [Fact]
    public void An_original_has_zero_runs()
    {
        // The game stores -1 runs for an original; normalisation must not carry it through.
        var result = BlueprintPasteParser.Parse("渡鸦级蓝图\t8\t16\t-1\t原图");

        var row = Assert.Single(result.Rows);
        Assert.True(row.IsBpo);
        Assert.Equal(0, row.Runs);
    }

    [Fact]
    public void Negative_runs_alone_mark_a_row_as_original()
    {
        // Even when the label is unclear, runs = -1 means original.
        var result = BlueprintPasteParser.Parse("某蓝图\t0\t0\t-1\t?");

        var row = Assert.Single(result.Rows);
        Assert.True(row.IsBpo);
        Assert.Equal(0, row.Runs);
    }

    [Fact]
    public void The_trailing_asterisk_is_not_part_of_the_name()
    {
        var result = BlueprintPasteParser.Parse("碳纤维蓝图*\t10\t20\t3\t拷贝");

        var row = Assert.Single(result.Rows);
        Assert.Equal("碳纤维蓝图", row.Name);
    }

    [Fact]
    public void Several_rows_keep_their_paste_order()
    {
        var raw = "A蓝图\t10\t20\t1\t拷贝\nB蓝图\t5\t10\t2\t拷贝\nC蓝图\t0\t0\t-1\t原图";
        var result = BlueprintPasteParser.Parse(raw);

        Assert.Equal(3, result.Rows.Count);
        Assert.Equal(["A蓝图", "B蓝图", "C蓝图"], result.Rows.Select(r => r.Name));
    }

    [Fact]
    public void A_line_with_too_few_columns_is_counted_as_malformed()
    {
        var result = BlueprintPasteParser.Parse("只有名字\n也\t只有\t三列");

        Assert.Empty(result.Rows);
        Assert.Equal(2, result.Malformed);
    }

    [Fact]
    public void A_line_with_non_numeric_levels_is_malformed()
    {
        var result = BlueprintPasteParser.Parse("蓝图\tabc\t20\t5\t拷贝");

        Assert.Empty(result.Rows);
        Assert.Equal(1, result.Malformed);
    }

    [Fact]
    public void Empty_input_yields_nothing()
    {
        Assert.Empty(BlueprintPasteParser.Parse(null).Rows);
        Assert.Empty(BlueprintPasteParser.Parse("").Rows);
        Assert.Empty(BlueprintPasteParser.Parse("   \n  ").Rows);
    }
}