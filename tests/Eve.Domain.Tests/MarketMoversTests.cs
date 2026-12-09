using Eve.Domain.Analytics;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>Market movers tests.</summary>
/// <remarks>
/// The cases below are the failures v1 recorded in its own comments. They are the reason
/// each threshold exists, so they are the right things to pin: if someone removes the
/// junk-volume filter or switches the median back to a mean, these go red.
/// </remarks>
public class MarketMoversTests
{
    private static readonly DateOnly Today = new(2026, 12, 9);

    private static MoverDay Day(int daysAgo, double average, double volume)
        => new(Today.AddDays(-daysAgo).ToString("yyyy-MM-dd"), average, volume);

    [Fact]
    public void A_steady_item_moving_up_is_reported()
    {
        // Recent window averages 120, base window averages 100 -> +20%.
        var history = new List<MoverDay>();
        for (var i = 0; i < 3; i++)
        {
            history.Add(Day(i, 120, 1000));
            history.Add(Day(i + 3, 100, 1000));
        }

        var result = MarketMovers.Compute(new Dictionary<int, IReadOnlyList<MoverDay>>() { [34] = history }, Today);

        var mover = Assert.Single(result);
        Assert.Equal(34, mover.TypeId);
        Assert.Equal(20.0, mover.ChangePercent, 2);
        Assert.Equal(120.0, mover.Price, 2);
    }

    [Fact]
    public void One_junk_volume_day_does_not_drag_the_window_price()
    {
        // The v1 碳铅弹 XL case: a day of "1 unit at 4.11" next to ~320 ISK days.
        // A mean would land near 240 and invent a huge change; the median ignores it.
        var history = new List<MoverDay>();
        for (var i = 0; i < 3; i++)
        {
            history.Add(Day(i, i == 0 ? 4.11 : 320, i == 0 ? 1 : 1000));
            history.Add(Day(i + 3, 320, 1000));
        }

        var result = MarketMovers.Compute(new Dictionary<int, IReadOnlyList<MoverDay>>() { [35] = history }, Today);

        var mover = Assert.Single(result);
        Assert.Equal(320.0, mover.Price, 1);
        Assert.Equal(0.0, mover.ChangePercent, 1);
    }

    [Fact]
    public void An_item_with_only_one_trading_day_is_excluded()
    {
        // A single trade is not a signal. v1 saw +161843% from one trade per day.
        var history = new List<MoverDay>();
        history.Add(Day(0, 500, 1000));   // one recent day only
        history.Add(Day(3, 100, 1000));
        history.Add(Day(4, 100, 1000));

        var result = MarketMovers.Compute(new Dictionary<int, IReadOnlyList<MoverDay>>() { [36] = history }, Today);

        Assert.Empty(result);
    }

    [Fact]
    public void An_item_below_the_volume_floor_is_excluded()
    {
        // 3 days of brisk movement but only 1 unit a day: noise, not a market.
        var history = new List<MoverDay>();
        for (var i = 0; i < 3; i++)
        {
            history.Add(Day(i, 800, 3));
            history.Add(Day(i + 3, 100, 3));
        }

        var result = MarketMovers.Compute(new Dictionary<int, IReadOnlyList<MoverDay>>() { [37] = history }, Today);

        Assert.Empty(result);
    }

    [Fact]
    public void A_bimodal_window_price_is_excluded()
    {
        // Same-day dump at 1 ISK plus normal trades at 1400: the "change" is noise.
        // Both prices carry real volume, so the junk filter keeps them and p90/p10 > 5.
        var history = new List<MoverDay>();
        for (var i = 0; i < 3; i++)
        {
            history.Add(Day(i, 1400, 500));
            history.Add(Day(i, 1, 500));
            history.Add(Day(i + 3, 700, 500));
        }

        var result = MarketMovers.Compute(new Dictionary<int, IReadOnlyList<MoverDay>>() { [38] = history }, Today);

        Assert.Empty(result);
    }

    [Fact]
    public void An_extreme_change_is_flagged_not_filtered()
    {
        // A real 200%+ move may be a genuine event or a data problem; the user decides.
        var history = new List<MoverDay>();
        for (var i = 0; i < 3; i++)
        {
            history.Add(Day(i, 400, 1000));
            history.Add(Day(i + 3, 100, 1000));
        }

        var result = MarketMovers.Compute(new Dictionary<int, IReadOnlyList<MoverDay>>() { [39] = history }, Today);

        var mover = Assert.Single(result);
        Assert.Equal(300.0, mover.ChangePercent, 2);
        Assert.True(mover.Extreme);
    }

    [Fact]
    public void Items_are_sorted_by_absolute_change_with_stable_ties()
    {
        var history = new Dictionary<int, IReadOnlyList<MoverDay>>();
        foreach (var (typeId, recent) in new[] { (10, 110.0), (20, 90.0), (5, 110.0) })
        {
            var rows = new List<MoverDay>();
            for (var i = 0; i < 3; i++)
            {
                rows.Add(Day(i, recent, 1000));
                rows.Add(Day(i + 3, 100, 1000));
            }

            history[typeId] = rows;
        }

        var result = MarketMovers.Compute(history, Today);

        // +10% and -10% tie on absolute change; type id breaks the tie (5 before 10).
        Assert.Equal([5, 10, 20], result.Select(m => m.TypeId));
    }

    [Fact]
    public void Limit_truncates_the_board()
    {
        var history = new Dictionary<int, IReadOnlyList<MoverDay>>();
        for (var typeId = 1; typeId <= 10; typeId++)
        {
            var rows = new List<MoverDay>();
            for (var i = 0; i < 3; i++)
            {
                rows.Add(Day(i, 100 + typeId, 1000));
                rows.Add(Day(i + 3, 100, 1000));
            }

            history[typeId] = rows;
        }

        var result = MarketMovers.Compute(history, Today, limit: 3);

        Assert.Equal(3, result.Count);
        // The largest moves belong to the highest type ids here.
        Assert.Equal([10, 9, 8], result.Select(m => m.TypeId));
    }

    [Fact]
    public void An_item_without_enough_history_stays_off_the_board()
    {
        // Recent window only: there is no baseline, so no change can be computed.
        var history = new List<MoverDay> { Day(0, 500, 1000), Day(1, 500, 1000), Day(2, 500, 1000) };

        var result = MarketMovers.Compute(new Dictionary<int, IReadOnlyList<MoverDay>>() { [40] = history }, Today);

        Assert.Empty(result);
    }
}