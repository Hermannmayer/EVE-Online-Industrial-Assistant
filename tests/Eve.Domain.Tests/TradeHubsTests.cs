using Eve.Domain.Market;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Locks the trade hub region ids to what the market database actually contains.</summary>
/// <remarks>
/// These ids were wrong before: the market page listed Hek as region 10000042 while the
/// downloaded prices live under 10000028, so choosing Hek returned an empty table and the
/// user could not tell an empty market from a broken query.
/// </remarks>
public sealed class TradeHubsTests
{
    [Fact]
    public void FiveHubsAreConfigured()
    {
        Assert.Equal(5, TradeHubs.All.Count);
    }

    [Fact]
    public void RegionIdsMatchTheDownloadedData()
    {
        // The five regions the price tables are keyed on. Changing one of these without
        // re-checking the database silently empties a hub.
        int[] expected = [10000002, 10000043, 10000032, 10000030, 10000028];
        Assert.Equal(expected, TradeHubs.All.Select(hub => hub.RegionId));
    }

    [Fact]
    public void HekUsesMoldenHeath()
    {
        Assert.Equal(10000028, TradeHubs.Hek.RegionId);
        Assert.Contains("摩登赫斯", TradeHubs.Hek.FullName, StringComparison.Ordinal);
    }

    [Fact]
    public void NoHubUsesARegionWithoutData()
    {
        // 10000042 (美特伯里斯) has zero rows in market_prices; it must not appear.
        Assert.DoesNotContain(TradeHubs.All, hub => hub.RegionId == 10000042);
    }

    [Fact]
    public void RegionIdsAreUnique()
    {
        Assert.Equal(TradeHubs.All.Count, TradeHubs.All.Select(hub => hub.RegionId).Distinct().Count());
    }

    [Theory]
    [InlineData(10000002, "吉他")]
    [InlineData(10000043, "艾玛")]
    [InlineData(10000028, "赫克")]
    public void NameOfResolvesKnownRegions(int regionId, string expected)
    {
        Assert.Equal(expected, TradeHubs.NameOf(regionId));
    }

    [Fact]
    public void NameOfFallsBackToTheIdSoUnknownRegionsAreVisible()
    {
        // Blank would look like "this row has no region" instead of "this is a region the
        // configuration does not know about" -- the latter is actionable.
        Assert.Equal("123", TradeHubs.NameOf(123));
    }
}