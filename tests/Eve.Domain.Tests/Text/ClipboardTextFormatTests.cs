using Eve.Domain.Text;
using Xunit;

namespace Eve.Domain.Tests.Text;

public sealed class ClipboardTextFormatTests
{
    [Fact]
    public void FormatRoundedIsk_rounds_and_formats_with_thousands_separators()
    {
        Assert.Equal("1,234,568", ClipboardTextFormat.FormatRoundedIsk(1234567.6));
        Assert.Equal("0", ClipboardTextFormat.FormatRoundedIsk(0.4));
    }

    [Fact]
    public void FormatEveMultibuy_outputs_game_multibuy_lines_for_positive_gaps()
    {
        var text = ClipboardTextFormat.FormatEveMultibuy([
            ("Tritanium", 1500.2),
            ("Pyerite", 0),
            ("Mexallon", 250),
        ]);
        Assert.Equal("Tritanium* 1501\nMexallon* 250", text);
    }

    [Fact]
    public void FormatMaterialRowTsv_uses_tab_and_rounded_thousands()
    {
        Assert.Equal("Tritanium\t12,345", ClipboardTextFormat.FormatMaterialRowTsv("Tritanium", 12345.2));
    }

    [Fact]
    public void FormatTsvRow_and_FormatCsv_escape_properly()
    {
        Assert.Equal("A\tB\tC", ClipboardTextFormat.FormatTsvRow(["A", "B", "C"]));
        var csv = ClipboardTextFormat.FormatCsv([
            ["Name", "Note"],
            ["Vexor, Navy", "Say \"Hi\""],
        ]);
        Assert.Equal("Name,Note\n\"Vexor, Navy\",\"Say \"\"Hi\"\"\"", csv);
    }

    [Fact]
    public void FormatNewlineList_and_FormatExactPrice_match_spec()
    {
        Assert.Equal("34\n35\n36", ClipboardTextFormat.FormatNewlineList(["34", "35", "36"]));
        Assert.Equal("1234.5", ClipboardTextFormat.FormatExactPrice(1234.50));
        Assert.Equal("500", ClipboardTextFormat.FormatExactPrice(500.0));
    }
}
