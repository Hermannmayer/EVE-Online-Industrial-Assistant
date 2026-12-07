using Eve.Domain;
using Xunit;

namespace Eve.Domain.Tests;

public class RoundingTests
{
    [Fact]
    public void Rounds_half_away_from_zero_by_default()
    {
        Assert.Equal(2.35m, Rounding.ToDecimals(2.345m, 2));
        Assert.Equal(-2.35m, Rounding.ToDecimals(-2.345m, 2));
    }

    [Fact]
    public void FloorToInteger_drops_fraction()
    {
        Assert.Equal(2m, Rounding.FloorToInteger(2.99m));
        Assert.Equal(-3m, Rounding.FloorToInteger(-2.01m));
    }
}
