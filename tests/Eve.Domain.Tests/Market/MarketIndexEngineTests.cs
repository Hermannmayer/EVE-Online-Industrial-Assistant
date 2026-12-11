using Eve.Domain.Market;
using Xunit;

namespace Eve.Domain.Tests.Market;

/// <summary>Domain tests for <see cref="MarketIndexCalculator"/> and the 5-index model.</summary>
public sealed class MarketIndexEngineTests
{
    [Fact]
    public void BuildCard_normalizes_to_base_100_and_computes_1d_and_7d_changes()
    {
        var series = new double[] { 100, 100, 100, 100, 100, 100, 100, 100, 110, 121 };
        var card = MarketIndexCalculator.BuildCard("MINERAL", "矿物指数", series);

        Assert.Equal("MINERAL", card.Code);
        Assert.Equal(121.0, card.CurrentValue);
        Assert.Equal(10.0, card.ChangePct1d);
        Assert.Equal(21.0, card.ChangePct7d);
        Assert.Equal(10, card.Sparkline30d.Count);
        Assert.Equal(100.0, card.Sparkline30d[0]);
    }

    [Fact]
    public void BuildCard_handles_empty_series_without_throwing()
    {
        var card = MarketIndexCalculator.BuildCard("T2_SHIP", "T2 舰船/装备指数", []);

        Assert.Equal("T2_SHIP", card.Code);
        Assert.Equal(0, card.CurrentValue);
        Assert.Empty(card.Sparkline30d);
    }
}
