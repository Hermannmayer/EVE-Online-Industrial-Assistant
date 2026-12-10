using Eve.Domain.Pricing;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Discount and exported text for the appraisal page.</summary>
/// <remarks>
/// The percentage is what is <b>kept</b>. Getting that backwards scales every total by
/// the discount instead of by its complement, which looks plausible on screen and is
/// wrong by a few percent of a billion.
/// </remarks>
public sealed class AppraisalMathTests
{
    [Fact]
    public void FullPercentageKeepsTheAmount()
    {
        Assert.Equal(1_000_000, AppraisalMath.ApplyDiscount(1_000_000, 100));
    }

    [Fact]
    public void NinetyFiveKeepsNinetyFivePercent()
    {
        Assert.Equal(950_000, AppraisalMath.ApplyDiscount(1_000_000, 95));
    }

    [Fact]
    public void DiscountIsNotAppliedTwice()
    {
        // 95 then 95 is 90.25%, not 90% and certainly not 95%.
        var once = AppraisalMath.ApplyDiscount(1_000_000, 95);
        Assert.Equal(902_500, AppraisalMath.ApplyDiscount(once, 95));
    }

    [Theory]
    [InlineData(150)]
    [InlineData(100)]
    public void PercentAboveHundredIsClampedToFull(double percent)
    {
        // Typing 150 means "no discount", not "value it higher than it is".
        Assert.Equal(1_000_000, AppraisalMath.ApplyDiscount(1_000_000, percent));
    }

    [Theory]
    [InlineData(-5)]
    [InlineData(0)]
    public void PercentAtOrBelowZeroIsZero(double percent)
    {
        Assert.Equal(0, AppraisalMath.ApplyDiscount(1_000_000, percent));
    }

    [Fact]
    public void NegativeAmountPassesThroughTheDiscount()
    {
        Assert.Equal(-95_000, AppraisalMath.ApplyDiscount(-100_000, 95));
    }

    [Fact]
    public void PriceListUsesNameTabPrice()
    {
        var text = AppraisalMath.FormatPriceList([("三钛合金", 1_000_000, 3.75)], 100);
        Assert.Equal("三钛合金\t3.75\n", text);
    }

    [Fact]
    public void PriceListAppliesTheDiscount()
    {
        var text = AppraisalMath.FormatPriceList([("三钛合金", 100, 10.0)], 95);
        Assert.Equal("三钛合金\t9.5\n", text);
    }

    [Fact]
    public void PriceListSkipsRowsWithoutAPrice()
    {
        // Writing 0 would paste a free offer into the contract window.
        var text = AppraisalMath.FormatPriceList(
            [("有价", 1, 5.0), ("无价", 1, null), ("也零", 1, 0.0)],
            100);
        Assert.Equal("有价\t5\n", text);
    }

    [Fact]
    public void PriceListCarriesNoQuantity()
    {
        // The contract window takes quantities from the items; a stray number next to the
        // name would be read as part of the price.
        var text = AppraisalMath.FormatPriceList([("三钛合金", 12345, 3.0)], 100);
        Assert.DoesNotContain("12345", text, StringComparison.Ordinal);
    }
}