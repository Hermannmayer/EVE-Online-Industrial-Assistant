using Eve.Domain.Orders;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Order export parser tests.</summary>
/// <remarks>
/// The inputs below reproduce the shapes v1 recorded from real files: a UTF-8 BOM, the
/// game's &lt;localized&gt; wrappers, and a trailing asterisk placeholder. Those details are
/// invisible in a clean sample and each one silently breaks parsing if dropped.
/// </remarks>
public class OrderExportParserTests
{
    private const string Header = "orderID,typeID,typeName,price,volEntered,volRemaining,bid,issued,duration,stationID,stationName,charID,isCorp";

    [Fact]
    public void A_header_driven_row_is_parsed_field_by_field()
    {
        var text = Header + "\n"
            + "12345,34,三钛合金,5.50,1000,750,True,2026-12-01 10:00:00,90,60003760,Jita IV,999,False";

        var result = OrderExportParser.Parse(text);

        Assert.True(result.UsedHeader);
        var order = Assert.Single(result.Orders);
        Assert.Equal(12345, order.OrderId);
        Assert.Equal(34, order.TypeId);
        Assert.Equal("三钛合金", order.TypeName);
        Assert.Equal(5.50, order.Price, 2);
        Assert.Equal(1000, order.VolumeTotal);
        Assert.Equal(750, order.VolumeRemain);
        Assert.True(order.IsBuy);
        Assert.Equal(60003760, order.LocationId);
        Assert.Equal(90, order.Duration);
        Assert.Equal(999, order.CharId);
        Assert.False(order.IsCorp);
    }

    [Fact]
    public void Column_order_and_naming_style_do_not_matter()
    {
        // Reordered, snake_case, mixed case: the alias table normalises all of it.
        var text = "price,vol_remaining,ORDER_ID,vol_entered,is_buy" + "\n"
            + "7.25,300,777,500,True";

        var result = OrderExportParser.Parse(text);

        var order = Assert.Single(result.Orders);
        Assert.Equal(777, order.OrderId);
        Assert.Equal(7.25, order.Price, 2);
        Assert.Equal(500, order.VolumeTotal);
        Assert.Equal(300, order.VolumeRemain);
    }

    [Fact]
    public void A_byte_order_mark_does_not_defeat_the_header()
    {
        // Real exports are UTF-8 with BOM. Without stripping it the first column is
        // "\uFEFForderID", the header is unrecognised, and the whole file silently
        // falls back to the heuristic path.
        var text = "\uFEFF" + Header + "\n"
            + "42,35,类晶体胶,100.00,10,10,False,2026-12-01 11:00:00,30,60003760,Jita,1,False";

        var result = OrderExportParser.Parse(text);

        Assert.True(result.UsedHeader);
        var order = Assert.Single(result.Orders);
        Assert.Equal(42, order.OrderId);
        Assert.Equal(35, order.TypeId);
    }

    [Fact]
    public void Localized_wrappers_are_unwrapped()
    {
        // The client wraps names as <localized hint="...">name*</localized>; storing the
        // markup verbatim would show tag soup instead of a station name.
        var text = Header + "\n"
            + "99,34,<localized hint=\"Tritanium\">三钛合金*</localized>,5.00,100,100,False,2026-12-01 12:00:00,90,60003760,<localized hint=\"Jita IV\">吉他 IV*</localized>,1,False";

        var result = OrderExportParser.Parse(text);

        var order = Assert.Single(result.Orders);
        Assert.Equal("三钛合金", order.TypeName);
        Assert.Equal("吉他 IV", order.LocationName);
    }

    [Fact]
    public void A_file_without_a_recognisable_header_uses_the_heuristic()
    {
        // No header row at all: the largest integer becomes the order id.
        var text = "55555,三钛合金,5.50,1000,750,sell,90天";

        var result = OrderExportParser.Parse(text);

        Assert.False(result.UsedHeader);
        var order = Assert.Single(result.Orders);
        Assert.Equal(55555, order.OrderId);
        Assert.False(order.IsBuy);
        Assert.Equal(5.50, order.Price, 2);
    }

    [Fact]
    public void Unrecognisable_rows_are_counted_not_thrown()
    {
        var text = Header + "\n"
            + "not,an,order,row\n"
            + "12345,34,三钛合金,5.50,1000,750,True,2026-12-01 10:00:00,90,60003760,Jita IV,999,False";

        var result = OrderExportParser.Parse(text);

        Assert.Single(result.Orders);
        Assert.Equal(1, result.Skipped);
    }

    [Fact]
    public void Empty_input_is_not_an_error()
    {
        Assert.Empty(OrderExportParser.Parse(null).Orders);
        Assert.Empty(OrderExportParser.Parse(string.Empty).Orders);
        Assert.Empty(OrderExportParser.Parse("   ").Orders);
    }

    [Fact]
    public void Tab_separated_rows_are_accepted()
    {
        var text = Header.Replace(",", "\t", StringComparison.Ordinal) + "\n"
            + "12345\t34\t三钛合金\t5.50\t1000\t750\tTrue\t2026-12-01 10:00:00\t90\t60003760\tJita IV\t999\tFalse";

        var result = OrderExportParser.Parse(text);

        var order = Assert.Single(result.Orders);
        Assert.Equal(12345, order.OrderId);
        Assert.Equal(34, order.TypeId);
    }
}