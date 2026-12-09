namespace Eve.Domain.Analytics;

/// <summary>One day of history used by the movers calculation.</summary>
/// <param name="Date">Day (ISO date string; ordering is lexical, which is why ISO is used).</param>
/// <param name="Average">Average traded price that day.</param>
/// <param name="Volume">Traded volume that day.</param>
public readonly record struct MoverDay(string Date, double Average, double Volume);

/// <summary>One entry of the market movers board.</summary>
/// <param name="TypeId">Item type id.</param>
/// <param name="Price">Volume-weighted median price over the recent window.</param>
/// <param name="ChangePercent">Change versus the previous equal-length window, in percent.</param>
/// <param name="Volume">Average daily volume over the recent window.</param>
/// <param name="VolumeRatio">Recent daily volume divided by the 30-day daily volume; null when undefined.</param>
/// <param name="Qualified">Whether the item passes the 30-day admission test.</param>
/// <param name="Extreme">Whether |change| reaches the extreme threshold.</param>
public readonly record struct MarketMover(
    int TypeId,
    double Price,
    double ChangePercent,
    double Volume,
    double? VolumeRatio,
    bool Qualified,
    bool Extreme);

/// <summary>Market movers: which items moved most over a short window.</summary>
/// <remarks>
/// <para>
/// Ported from v1 <c>services/market_movers_service.py</c>. **Every threshold here was
/// tuned against real failures**, so the constants carry their reasons:
/// with the naive version, 199 of 200 entries qualified and the top of the board was
/// noise -- single trades and items with no usable baseline.
/// </para>
/// <para>
/// The window price is a **volume-weighted median, not a VWAP**. Measured cases:
/// one day of "1 unit at 4.11" dragged a 320 ISK window average to 4 (+7688%), and one
/// day of "310,000 units at 250" pulled a 31 ISK window to 250. A median ignores both.
/// </para>
/// <para>
/// Items whose window price is bimodal are excluded, not ranked: when the same day has
/// both a 1 ISK dump and ~1400 ISK normal trades, the "change" is pure noise. The
/// weighted p90/p10 ratio catches that.
/// </para>
/// <para>
/// **Pure functions**: no database, no clock. Callers supply the days.
/// </para>
/// </remarks>
public static class MarketMovers
{
    /// <summary>Minimum average daily volume to appear at all.</summary>
    public const double MinDailyVolume = 5.0;

    /// <summary>Minimum days with trading in the recent window.</summary>
    public const int MinTradingDays = 2;

    /// <summary>Minimum days with trading in the base window.</summary>
    public const int MinBaseDays = 1;

    /// <summary>|change| at or above this is flagged extreme (never filtered out).</summary>
    public const double ExtremeChangePercent = 200.0;

    /// <summary>Maximum allowed price spread (weighted p90/p10) inside a window.</summary>
    public const double MaxWindowSpread = 5.0;

    /// <summary>Days below this fraction of the median volume are ignored when pricing.</summary>
    public const double JunkVolumeRatio = 0.05;

    /// <summary>Days in the admission window.</summary>
    public const int AdmissionDays = 30;

    /// <summary>Minimum days covered to qualify for the board.</summary>
    public const int AdmissionMinCoveredDays = 5;

    /// <summary>Compute the movers board.</summary>
    /// <param name="daysByType">Per-type history, each list in ascending date order.</param>
    /// <param name="today">Reference day; the recent window ends here.</param>
    /// <param name="windowDays">Window length in days (v1 default 3).</param>
    /// <param name="limit">Maximum entries.</param>
    /// <param name="qualifiedOnly">Keep only items passing the admission test.</param>
    /// <returns>Entries sorted by descending absolute change, ties by type id.</returns>
    public static IReadOnlyList<MarketMover> Compute(
        IReadOnlyDictionary<int, IReadOnlyList<MoverDay>> daysByType,
        DateOnly today,
        int windowDays = 3,
        int limit = 50,
        bool qualifiedOnly = false)
    {
        ArgumentNullException.ThrowIfNull(daysByType);

        var window = Math.Max(1, windowDays);
        var top = Math.Max(0, limit);
        var recentStart = today.AddDays(-(window - 1)).ToString("yyyy-MM-dd");
        var prevStart = today.AddDays(-((2 * window) - 1)).ToString("yyyy-MM-dd");
        var prevEnd = today.AddDays(-window).ToString("yyyy-MM-dd");

        var items = new List<MarketMover>();
        foreach (var (typeId, rows) in daysByType)
        {
            var recent = rows.Where(r => string.CompareOrdinal(r.Date, recentStart) >= 0).ToList();
            var baseRows = rows
                .Where(r => string.CompareOrdinal(r.Date, prevStart) >= 0
                    && string.CompareOrdinal(r.Date, prevEnd) <= 0)
                .ToList();

            var turnover30 = rows.Sum(r => r.Average * r.Volume);
            var volume30 = rows.Sum(r => r.Volume);

            var priceInfo = WindowPrice(recent);
            var baseInfo = WindowPrice(baseRows);
            if (priceInfo is null || baseInfo is null)
            {
                // No computable change: stay off the board rather than show a fake 0%.
                continue;
            }

            var (price, spreadRecent) = priceInfo.Value;
            var (basePrice, spreadBase) = baseInfo.Value;
            if (basePrice <= 0
                || spreadRecent > MaxWindowSpread
                || spreadBase > MaxWindowSpread)
            {
                continue;
            }

            var qualified = turnover30 > 0 && rows.Count >= AdmissionMinCoveredDays;
            if (qualifiedOnly && !qualified)
            {
                continue;
            }

            var volume = recent.Sum(r => r.Volume) / window;
            var baseVolume = baseRows.Sum(r => r.Volume) / window;
            var volumeRatio = volume30 > 0 ? volume / (volume30 / AdmissionDays) : (double?)null;

            if (volume < MinDailyVolume
                || recent.Count < MinTradingDays
                || baseRows.Count < MinBaseDays
                || baseVolume < MinDailyVolume)
            {
                continue;
            }

            var change = ((price / basePrice) - 1.0) * 100.0;
            items.Add(new MarketMover(
                typeId,
                Math.Round(price, 2),
                Math.Round(change, 2),
                Math.Round(volume, 2),
                volumeRatio is null ? null : Math.Round(volumeRatio.Value, 4),
                qualified,
                Math.Abs(change) >= ExtremeChangePercent));
        }

        // Ties break on type id so the same data always produces the same order.
        return items
            .OrderByDescending(m => Math.Abs(m.ChangePercent))
            .ThenBy(m => m.TypeId)
            .Take(top)
            .ToList();
    }

    /// <summary>Weighted median price and stability for one window.</summary>
    /// <param name="rows">Days in the window.</param>
    /// <returns>Price and spread; null when nothing usable.</returns>
    private static (double Price, double Spread)? WindowPrice(IReadOnlyList<MoverDay> rows)
    {
        if (rows.Count == 0)
        {
            return null;
        }

        // Step 1: drop junk-volume days. One "1 unit @4.11" day would otherwise move a
        // 320 ISK window to 4.
        var volumes = rows.Select(r => r.Volume).OrderBy(v => v).ToList();
        var medianVolume = volumes[volumes.Count / 2];
        var floor = Math.Max(1.0, medianVolume * JunkVolumeRatio);

        var kept = rows.Where(r => r.Volume >= floor && r.Average > 0)
            .Select(r => (Price: r.Average, Volume: r.Volume))
            .ToList();
        if (kept.Count == 0)
        {
            kept = rows.Where(r => r.Average > 0)
                .Select(r => (Price: r.Average, Volume: r.Volume))
                .ToList();
        }

        if (kept.Count == 0)
        {
            return null;
        }

        // Step 2: the window price is a weighted median, not a mean.
        kept.Sort((a, b) => a.Price.CompareTo(b.Price));
        var price = WeightedQuantile(kept, 0.5);
        var p10 = WeightedQuantile(kept, 0.1);
        var p90 = WeightedQuantile(kept, 0.9);

        // Step 3: p90/p10 flags bimodal prices, whose "change" is noise.
        var spread = p10 > 0 ? p90 / p10 : double.PositiveInfinity;
        return (price, spread);
    }

    /// <summary>Volume-weighted quantile.</summary>
    /// <param name="pairs">Price/volume pairs sorted by price ascending.</param>
    /// <param name="q">Quantile in [0,1].</param>
    /// <returns>The quantile price.</returns>
    private static double WeightedQuantile(List<(double Price, double Volume)> pairs, double q)
    {
        var total = pairs.Sum(p => p.Volume);
        if (total <= 0)
        {
            var index = Math.Min(pairs.Count - 1, (int)(q * pairs.Count));
            return pairs[index].Price;
        }

        var target = total * q;
        var accumulated = 0.0;
        foreach (var (price, volume) in pairs)
        {
            accumulated += volume;
            if (accumulated >= target)
            {
                return price;
            }
        }

        return pairs[^1].Price;
    }
}