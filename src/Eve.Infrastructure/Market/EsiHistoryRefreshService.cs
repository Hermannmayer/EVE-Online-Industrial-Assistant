using System.Globalization;
using System.Net;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Application.Market;
using Eve.Domain.Market;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Market;

/// <summary>Fetches daily price history from ESI (SQLite).</summary>
/// <remarks>Reads/writes mkt.price_history only.</remarks>
public sealed class EsiHistoryRefreshService : IPriceHistoryRefreshService
{
    private const string BaseUrl = "https://esi.evetech.net/latest";

    /// <summary>Hour (UTC) at which ESI rolls the history forward.</summary>
    private const int UpdateHourUtc = 11;

    /// <summary>Minute (UTC) of the history rollover.</summary>
    private const int UpdateMinuteUtc = 5;

    /// <summary>Concurrent requests in flight.</summary>
    /// <remarks>
    /// The history endpoint is one request per type, so a few hundred types serialised
    /// would take minutes. Eight matches the existing order-book refresh.
    /// </remarks>
    private const int Concurrency = 8;

    private readonly HttpClient _http;
    private readonly EveDatabase _database;
    private readonly TimeProvider _clock;

    /// <summary>Create the service.</summary>
    /// <param name="http">HTTP client.</param>
    /// <param name="database">Database.</param>
    /// <param name="clock">Clock, for the rollover comparison.</param>
    public EsiHistoryRefreshService(HttpClient http, EveDatabase database, TimeProvider? clock = null)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(database);
        _http = http;
        _database = database;
        _clock = clock ?? TimeProvider.System;
    }

    /// <summary>Progress callback.</summary>
    /// <remarks>
    /// Hundreds of requests take minutes; without progress there is no way to tell
    /// "still running" from "hung", which has cost this project time before.
    /// </remarks>
    public Action<string>? Progress { get; set; }

    /// <inheritdoc />
    public async Task<HistoryRefreshResult> RefreshAsync(
        IReadOnlyCollection<int>? typeIds = null,
        int regionId = 10000002,
        CancellationToken cancellationToken = default)
    {
        var types = typeIds is { Count: > 0 } ? typeIds.ToList() : LoadTrackedTypes(regionId);
        if (types.Count == 0)
        {
            return new HistoryRefreshResult(0, 0, 0, 0);
        }

        var rollover = LastRollover(_clock.GetUtcNow());
        var fresh = LoadFreshTypes(regionId, rollover);
        var stale = types.Where(t => !fresh.Contains(t)).ToList();

        var fetched = 0;
        var written = 0;
        using var gate = new SemaphoreSlim(Concurrency);

        var tasks = stale.Select(async typeId =>
        {
            await gate.WaitAsync(cancellationToken).ConfigureAwait(false);
            try
            {
                var rows = await FetchAsync(typeId, regionId, cancellationToken).ConfigureAwait(false);
                if (rows.Count == 0)
                {
                    return;
                }

                Interlocked.Increment(ref fetched);
                Interlocked.Add(ref written, Save(typeId, regionId, rows));
            }
            catch (HttpRequestException)
            {
                // One unreachable type must not abort the batch.
            }
            catch (TaskCanceledException) when (!cancellationToken.IsCancellationRequested)
            {
                // Per-request timeout: same reasoning as above.
            }
            finally
            {
                gate.Release();
            }
        });

        await Task.WhenAll(tasks).ConfigureAwait(false);
        Progress?.Invoke($"行情历史：已更新 {fetched} 个物品，写入 {written} 行");

        return new HistoryRefreshResult(types.Count, types.Count - stale.Count, fetched, written);
    }

    /// <summary>The most recent rollover instant at or before <paramref name="now"/>.</summary>
    /// <param name="now">Current time.</param>
    /// <returns>Rollover instant in UTC.</returns>
    /// <remarks>
    /// Comparing against this instant instead of the previous click means a refresh at
    /// 11:04 and another at 11:06 pulls data twice, which is exactly what the daily
    /// cadence is supposed to prevent.
    /// </remarks>
    private static DateTimeOffset LastRollover(DateTimeOffset now)
    {
        var utc = now.ToUniversalTime();
        var candidate = new DateTimeOffset(
            utc.Year, utc.Month, utc.Day, UpdateHourUtc, UpdateMinuteUtc, 0, TimeSpan.Zero);

        return utc >= candidate ? candidate : candidate.AddDays(-1);
    }

    private List<int> LoadTrackedTypes(int regionId)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market);
        using var command = scope.CreateCommand("""
            SELECT DISTINCT type_id FROM mkt.price_history WHERE region_id = $region
            UNION
            SELECT DISTINCT type_id FROM mkt.market_prices WHERE region_id = $region
            """);
        command.Parameters.AddWithValue("$region", regionId);

        using var reader = command.ExecuteReader();
        var types = new List<int>();
        while (reader.Read())
        {
            types.Add(reader.GetInt32(0));
        }

        return types;
    }

    private HashSet<int> LoadFreshTypes(int regionId, DateTimeOffset rollover)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market);
        using var command = scope.CreateCommand("""
            SELECT DISTINCT type_id FROM mkt.price_history
            WHERE region_id = $region AND fetched_at >= $since
            """);
        command.Parameters.AddWithValue("$region", regionId);
        command.Parameters.AddWithValue("$since", rollover.UtcDateTime.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture));

        using var reader = command.ExecuteReader();
        var fresh = new HashSet<int>();
        while (reader.Read())
        {
            fresh.Add(reader.GetInt32(0));
        }

        return fresh;
    }

    private async Task<List<HistoryRow>> FetchAsync(int typeId, int regionId, CancellationToken cancellationToken)
    {
        var url = $"{BaseUrl}/markets/{regionId}/history/?type_id={typeId}";
        using var response = await _http.GetAsync(url, cancellationToken).ConfigureAwait(false);

        // 404 means the type simply has no history in this region; that is a normal
        // answer, not a failure, and must not touch the existing rows.
        if (response.StatusCode == HttpStatusCode.NotFound)
        {
            return [];
        }

        response.EnsureSuccessStatusCode();
        var text = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
        if (JsonNode.Parse(text) is not JsonArray array)
        {
            return [];
        }

        var rows = new List<HistoryRow>(array.Count);
        foreach (var node in array)
        {
            if (node is not JsonObject entry)
            {
                continue;
            }

            var date = entry["date"]?.GetValue<string>();
            if (string.IsNullOrWhiteSpace(date))
            {
                continue;
            }

            rows.Add(new HistoryRow(
                date,
                Number(entry, "average"),
                Number(entry, "highest"),
                Number(entry, "lowest"),
                (long)Number(entry, "volume"),
                (long)Number(entry, "order_count")));
        }

        return rows;
    }

    private static double Number(JsonObject entry, string key)
        => entry[key] is JsonValue value && value.TryGetValue<double>(out var number) ? number : 0;

    private int Save(int typeId, int regionId, List<HistoryRow> rows)
    {
        using var scope = _database.Acquire(DatabaseAlias.Market);
        using var transaction = scope.Connection.BeginTransaction();
        var written = 0;

        foreach (var row in rows)
        {
            using var command = scope.CreateCommand("""
                INSERT INTO mkt.price_history
                    (type_id, region_id, date, average, highest, lowest, volume, order_count, fetched_at)
                VALUES ($type, $region, $date, $avg, $high, $low, $volume, $orders, $fetched)
                ON CONFLICT(type_id, region_id, date) DO UPDATE SET
                    average = excluded.average,
                    highest = excluded.highest,
                    lowest = excluded.lowest,
                    volume = excluded.volume,
                    order_count = excluded.order_count,
                    fetched_at = excluded.fetched_at
                """);
            command.Parameters.AddWithValue("$type", typeId);
            command.Parameters.AddWithValue("$region", regionId);
            command.Parameters.AddWithValue("$date", row.Date);
            command.Parameters.AddWithValue("$avg", row.Average);
            command.Parameters.AddWithValue("$high", row.Highest);
            command.Parameters.AddWithValue("$low", row.Lowest);
            command.Parameters.AddWithValue("$volume", row.Volume);
            command.Parameters.AddWithValue("$orders", row.OrderCount);
            command.Parameters.AddWithValue(
                "$fetched",
                _clock.GetUtcNow().UtcDateTime.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture));
            written += command.ExecuteNonQuery();
        }

        transaction.Commit();
        return written;
    }

    private readonly record struct HistoryRow(
        string Date,
        double Average,
        double Highest,
        double Lowest,
        long Volume,
        long OrderCount);
}