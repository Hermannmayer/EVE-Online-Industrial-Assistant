using System.Collections.Concurrent;
using Eve.Application.Market;
using Eve.Domain.Market;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Market;

/// <summary>Computes the five market indices from <c>mkt.price_history</c> with a 600s cache.</summary>
/// <param name="database">Connection factory.</param>
public sealed class SqliteMarketIndexService(EveDatabase database) : IMarketIndexService
{
    private const int PlexTypeId = 44992;
    private const int GlobalPlexRegionId = 19000001;
    private static readonly TimeSpan CacheTtl = TimeSpan.FromSeconds(600);
    private readonly ConcurrentDictionary<int, (DateTimeOffset CachedAt, MarketIndexSnapshot Snapshot)> _cache = new();

    private static readonly (string Code, string Name, int[] TypeIds)[] IndexDefinitions =
    [
        ("MINERAL", "矿物指数", [34, 35, 36, 37, 38, 39, 40, 11399]),
        ("SALVAGE_PI", "打捞/行星指数", [25595, 25605, 2393, 2396, 3683, 3645]),
        ("MOON_REACT", "月矿反应指数", [16634, 16635, 16636, 16637, 16670, 16671, 16672, 16673]),
        ("PLEX_INJECTOR", "PLEX/脑浆指数", [PlexTypeId, 40520]),
        ("T2_SHIP", "T2 舰船/装备指数", [11176, 11186, 11993, 12005, 22456, 22460]),
    ];

    /// <inheritdoc />
    public Task<MarketIndexSnapshot> ComputeSnapshotAsync(int regionId = 10000002, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();

        var now = DateTimeOffset.UtcNow;
        if (_cache.TryGetValue(regionId, out var entry) && (now - entry.CachedAt) < CacheTtl)
        {
            return Task.FromResult(entry.Snapshot);
        }

        var cards = new List<MarketIndexCard>(IndexDefinitions.Length);
        foreach (var (code, name, typeIds) in IndexDefinitions)
        {
            ct.ThrowIfCancellationRequested();
            var effectiveRegion = string.Equals(code, "PLEX_INJECTOR", StringComparison.Ordinal)
                ? GlobalPlexRegionId
                : regionId;
            var series = LoadDailyComposite(typeIds, effectiveRegion);
            if (series.Count == 0 && effectiveRegion != regionId)
            {
                series = LoadDailyComposite(typeIds, regionId);
            }

            cards.Add(MarketIndexCalculator.BuildCard(code, name, series));
        }

        var snapshot = new MarketIndexSnapshot(now, cards);
        _cache[regionId] = (now, snapshot);
        return Task.FromResult(snapshot);
    }

    private List<double> LoadDailyComposite(int[] typeIds, int regionId)
    {
        var byDate = new SortedDictionary<string, (double WeightedSum, long Volume)>(StringComparer.Ordinal);
        try
        {
            using var scope = database.AcquireReadOnly(DatabaseAlias.Market);
            var idList = string.Join(',', typeIds);
            using var command = scope.CreateCommand(
                $"SELECT date, average, volume FROM mkt.price_history " +
                $"WHERE region_id = $region AND type_id IN ({idList}) " +
                $"AND date >= date('now', '-35 day') " +
                $"ORDER BY date ASC");
            command.Parameters.AddWithValue("$region", regionId);

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var date = reader.IsDBNull(0) ? string.Empty : reader.GetString(0);
                var avg = reader.IsDBNull(1) ? 0.0 : reader.GetDouble(1);
                var vol = reader.IsDBNull(2) ? 0L : Math.Max(1L, reader.GetInt64(2));
                if (string.IsNullOrEmpty(date) || avg <= 0)
                {
                    continue;
                }

                byDate.TryGetValue(date, out var cur);
                byDate[date] = (cur.WeightedSum + (avg * vol), cur.Volume + vol);
            }
        }
        catch (SqliteException)
        {
            return [];
        }

        return byDate.Values
            .Where(v => v.Volume > 0)
            .Select(v => v.WeightedSum / v.Volume)
            .ToList();
    }
}
