using Eve.Kernel;
using Xunit;

namespace Eve.Domain.Tests.Kernel;

public class IskTests
{
    [Fact]
    public void Exact_display_uses_thousand_separators_and_two_decimals()
    {
        var isk = new Isk(1_234_567.891m);

        Assert.Equal("1,234,567.89", isk.ToExactString());
        Assert.Equal("1,234,567.89", isk.ToString());
    }

    [Theory]
    [InlineData("999.5", 999.5)]
    [InlineData("1.5K", 1500)]
    [InlineData("-2.25K", -2250)]
    [InlineData("1.23M", 1_230_000)]
    [InlineData("1B", 1_000_000_000)]
    [InlineData("2.5T", 2_500_000_000_000)]
    public void Compact_display_uses_one_suffix_step(string expected, double amount)
    {
        var isk = new Isk((decimal)amount);

        Assert.Equal(expected, isk.ToCompactString());
    }

    [Theory]
    [InlineData("1,234.5", 1234.5)]
    [InlineData("1.5K", 1500)]
    [InlineData("2m", 2_000_000)]
    [InlineData("1234 isk", 1234)]
    [InlineData("-45.25", -45.25)]
    public void TryParse_accepts_common_inputs(string text, double expected)
    {
        Assert.True(Isk.TryParse(text, out var parsed));
        Assert.Equal((decimal)expected, parsed.Amount);
    }

    [Theory]
    [InlineData("")]
    [InlineData("   ")]
    [InlineData("abc")]
    [InlineData(null)]
    public void TryParse_rejects_garbage(string? text)
    {
        Assert.False(Isk.TryParse(text, out var parsed));
        Assert.Equal(Isk.Zero, parsed);
    }

    [Fact]
    public void Arithmetic_keeps_decimal_precision()
    {
        var sum = new Isk(0.1m) + new Isk(0.2m);

        Assert.Equal(0.3m, sum.Amount);
        Assert.True(new Isk(2m) > new Isk(1m));
    }
}
