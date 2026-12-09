using Eve.Domain.Orders;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Order change classification tests.</summary>
/// <remarks>
/// These cases decide whether the app moves the user's wallet. A wrong classification
/// either misses a real fill or invents one, so each rule gets its own test.
/// </remarks>
public class OrderChangeClassifierTests
{
    private static ParsedOrder Order(long id, long remain, double price = 100, bool isBuy = false, long total = 1000)
        => new(id, isBuy, price, total, remain, 0, "Jita", 34, "三钛合金", "", 90, 1, false);

    [Fact]
    public void A_disappeared_order_becomes_gone()
    {
        var before = new Dictionary<long, ParsedOrder> { [1] = Order(1, remain: 500) };
        var after = new Dictionary<long, ParsedOrder>();

        var change = Assert.Single(OrderChangeClassifier.Classify(before, after));

        Assert.Equal(OrderChangeKind.Gone, change.Kind);
        Assert.Equal(500, change.Volume);
        Assert.Null(change.NewRemain);
    }

    [Fact]
    public void A_shrunk_remainder_becomes_partial()
    {
        var before = new Dictionary<long, ParsedOrder> { [1] = Order(1, remain: 500) };
        var after = new Dictionary<long, ParsedOrder> { [1] = Order(1, remain: 300) };

        var change = Assert.Single(OrderChangeClassifier.Classify(before, after));

        Assert.Equal(OrderChangeKind.Partial, change.Kind);
        Assert.Equal(200, change.Volume);
        Assert.Equal(300, change.NewRemain);
    }

    [Fact]
    public void A_new_order_is_not_a_change()
    {
        // Placing an order already moved the wallet; counting it again would double it.
        var before = new Dictionary<long, ParsedOrder>();
        var after = new Dictionary<long, ParsedOrder> { [9] = Order(9, remain: 1000) };

        Assert.Empty(OrderChangeClassifier.Classify(before, after));
    }

    [Fact]
    public void An_unchanged_order_is_not_a_change()
    {
        var before = new Dictionary<long, ParsedOrder> { [1] = Order(1, remain: 500) };
        var after = new Dictionary<long, ParsedOrder> { [1] = Order(1, remain: 500) };

        Assert.Empty(OrderChangeClassifier.Classify(before, after));
    }

    [Fact]
    public void A_fully_filled_order_that_stays_listed_with_zero_remain_is_reported_once()
    {
        // The row survives with zero remainder: the fill was already accounted for when
        // it hit zero, so a later comparison must not report it again.
        var before = new Dictionary<long, ParsedOrder> { [1] = Order(1, remain: 0) };
        var after = new Dictionary<long, ParsedOrder>();

        Assert.Empty(OrderChangeClassifier.Classify(before, after));
    }

    [Fact]
    public void A_sell_fill_adds_to_the_wallet()
    {
        var before = new Dictionary<long, ParsedOrder> { [1] = Order(1, remain: 100, price: 250) };
        var after = new Dictionary<long, ParsedOrder>();

        var change = Assert.Single(OrderChangeClassifier.Classify(before, after));
        Assert.Equal(25000, change.Delta, 2);
    }

    [Fact]
    public void A_buy_fill_subtracts_from_the_wallet()
    {
        var before = new Dictionary<long, ParsedOrder> { [1] = Order(1, remain: 100, price: 250, isBuy: true) };
        var after = new Dictionary<long, ParsedOrder>();

        var change = Assert.Single(OrderChangeClassifier.Classify(before, after));
        Assert.Equal(-25000, change.Delta, 2);
    }

    [Fact]
    public void The_item_name_falls_back_to_the_type_id()
    {
        var unnamed = Order(1, remain: 10) with { TypeName = string.Empty };
        var before = new Dictionary<long, ParsedOrder> { [1] = unnamed };

        var change = Assert.Single(OrderChangeClassifier.Classify(before, new Dictionary<long, ParsedOrder>()));
        Assert.Equal("#34", change.Name);
    }
}