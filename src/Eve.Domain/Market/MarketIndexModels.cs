namespace Eve.Domain.Market;

/// <summary>One market index summary card with 1-day/7-day changes and a 30-day sparkline.</summary>
/// <param name="Code">Stable index code (<c>MINERAL</c>, <c>SALVAGE_PI</c>, <c>MOON_REACT</c>, <c>PLEX_INJECTOR</c>, <c>T2_SHIP</c>).</param>
/// <param name="Name">Localized display name.</param>
/// <param name="CurrentValue">Latest index value (base 100.0).</param>
/// <param name="ChangePct1d">1-day percentage change.</param>
/// <param name="ChangePct7d">7-day percentage change.</param>
/// <param name="Sparkline30d">Up to 30 daily index values in chronological order.</param>
public sealed record MarketIndexCard(
    string Code,
    string Name,
    double CurrentValue,
    double ChangePct1d,
    double ChangePct7d,
    IReadOnlyList<double> Sparkline30d);

/// <summary>Snapshot of all five market indices at a point in time.</summary>
/// <param name="ComputedAt">UTC timestamp when the snapshot was computed.</param>
/// <param name="Indices">The five index cards.</param>
public sealed record MarketIndexSnapshot(
    DateTimeOffset ComputedAt,
    IReadOnlyList<MarketIndexCard> Indices);

/// <summary>Pure index calculation helpers (base = 100.0 on the first day of the series).</summary>
public static class MarketIndexCalculator
{
    /// <summary>Build a <see cref="MarketIndexCard"/> from chronological daily composite prices.</summary>
    /// <param name="code">Index code.</param>
    /// <param name="name">Display name.</param>
    /// <param name="dailySeries">Chronological daily composite values.</param>
    /// <returns>Computed index card.</returns>
    public static MarketIndexCard BuildCard(string code, string name, IReadOnlyList<double> dailySeries)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(code);
        ArgumentException.ThrowIfNullOrWhiteSpace(name);
        ArgumentNullException.ThrowIfNull(dailySeries);

        var valid = dailySeries.Where(v => v > 0 && double.IsFinite(v)).TakeLast(30).ToList();
        if (valid.Count == 0)
        {
            return new MarketIndexCard(code, name, 0, 0, 0, []);
        }

        var baseline = valid[0];
        var sparkline = valid.Select(v => Math.Round((v / baseline) * 100.0, 2)).ToList();
        var current = sparkline[^1];
        var pct1d = sparkline.Count >= 2 && sparkline[^2] > 0
            ? Math.Round(((current - sparkline[^2]) / sparkline[^2]) * 100.0, 2)
            : 0;
        var prev7Index = Math.Max(0, sparkline.Count - 8);
        var pct7d = sparkline.Count >= 2 && sparkline[prev7Index] > 0
            ? Math.Round(((current - sparkline[prev7Index]) / sparkline[prev7Index]) * 100.0, 2)
            : 0;

        return new MarketIndexCard(code, name, current, pct1d, pct7d, sparkline);
    }
}
