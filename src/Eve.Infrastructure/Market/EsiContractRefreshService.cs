using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Application.Market;
using Eve.Domain.Market;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Market;

/// <summary>Fetches public contracts from ESI (SQLite).</summary>
/// <remarks>Reads/writes mkt.public_contracts only; never touches contract_items.</remarks>
public sealed class EsiContractRefreshService : IContractRefreshService
{
    private const string BaseUrl = "https://esi.evetech.net/latest";

    /// <summary>The four trade hubs, matching v1's TRADE_HUB_IDS.</summary>
    /// <remarks>
    /// Scanning every region would be thousands of pages for data the app never shows;
    /// the contract page is a hub tool.
    /// </remarks>
    private static readonly int[] TradeHubRegions = [10000002, 10000043, 10000032, 10000030];

    /// <summary>Hard cap on pages per region.</summary>
    /// <remarks>
    /// A malformed X-Pages header would otherwise turn into an unbounded loop. The forge
    /// runs about 70 pages, so 200 leaves generous headroom.
    /// </remarks>
    private const int MaxPages = 200;

    private readonly HttpClient _http;
    private readonly EveDatabase _database;
    private readonly TimeProvider _clock;

    /// <summary>Create the service.</summary>
    /// <param name="http">HTTP client.</param>
    /// <param name="database">Database.</param>
    /// <param name="clock">Clock, for the round marker.</param>
    public EsiContractRefreshService(HttpClient http, EveDatabase database, TimeProvider? clock = null)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(database);
        _http = http;
        _database = database;
        _clock = clock ?? TimeProvider.System;
    }

    /// <summary>Progress callback.</summary>
    /// <remarks>Dozens of pages take a while; silence is indistinguishable from a hang.</remarks>
    public Action<string>? Progress { get; set; }

    /// <inheritdoc />
    public async Task<ContractRefreshResult> RefreshAsync(
        IReadOnlyCollection<int>? regionIds = null,
        CancellationToken cancellationToken = default)
    {
        var regions = regionIds is { Count: > 0 } ? regionIds : TradeHubRegions;

        // One marker per run, with sub-second precision: two runs in the same second must
        // not share a marker, or the second run's delete would spare rows it should drop.
        var marker = _clock.GetUtcNow().UtcDateTime
            .ToString("yyyy-MM-dd HH:mm:ss.ffffff", CultureInfo.InvariantCulture);

        var written = 0;
        var removed = 0;
        var incomplete = 0;

        foreach (var regionId in regions)
        {
            cancellationToken.ThrowIfCancellationRequested();

            var (contracts, complete) = await FetchRegionAsync(regionId, cancellationToken)
                .ConfigureAwait(false);

            if (!complete)
            {
                // Keep everything already stored. A partial listing says nothing about
                // which contracts disappeared.
                incomplete++;
                Progress?.Invoke($"区域 {regionId} 合同拉取不完整，保留旧数据");
                continue;
            }

            var (regionWritten, regionRemoved) = SaveRegion(regionId, contracts, marker);
            written += regionWritten;
            removed += regionRemoved;
            Progress?.Invoke($"区域 {regionId}：写入 {regionWritten} 条，清理 {regionRemoved} 条");
        }

        return new ContractRefreshResult(regions.Count, written, removed, incomplete);
    }

    /// <summary>Return contract ids whose items still need to be fetched, excluding <c>courier</c> contracts.</summary>
    /// <param name="limit">Maximum number of contract ids to return.</param>
    /// <returns>Pending contract ids.</returns>
    public IReadOnlyList<long> GetPendingItemContractIds(int limit = 200)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market);
        using var command = scope.CreateCommand(
            "SELECT contract_id FROM mkt.public_contracts " +
            "WHERE COALESCE(type, '') <> 'courier' AND items_fetched_at IS NULL " +
            "ORDER BY contract_id LIMIT $limit");
        command.Parameters.AddWithValue("$limit", Math.Max(1, limit));

        var ids = new List<long>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            ids.Add(reader.GetInt64(0));
        }

        return ids;
    }

    private async Task<(List<JsonObject> Contracts, bool Complete)> FetchRegionAsync(
        int regionId,
        CancellationToken cancellationToken)
    {
        var all = new List<JsonObject>();
        var totalPages = 1;

        for (var page = 1; page <= Math.Min(totalPages, MaxPages); page++)
        {
            var url = $"{BaseUrl}/contracts/public/{regionId}/?page={page}";

            HttpResponseMessage response;
            try
            {
                response = await _http.GetAsync(url, cancellationToken).ConfigureAwait(false);
            }
            catch (HttpRequestException)
            {
                return (all, false);
            }
            catch (TaskCanceledException) when (!cancellationToken.IsCancellationRequested)
            {
                return (all, false);
            }

            using (response)
            {
                if (!response.IsSuccessStatusCode)
                {
                    return (all, false);
                }

                if (page == 1 && response.Headers.TryGetValues("X-Pages", out var values))
                {
                    var first = values.FirstOrDefault();
                    if (int.TryParse(first, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed)
                        && parsed > 0)
                    {
                        totalPages = parsed;
                    }
                }

                var text = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
                JsonNode? node;
                try
                {
                    node = JsonNode.Parse(text);
                }
                catch (JsonException)
                {
                    return (all, false);
                }

                if (node is not JsonArray array)
                {
                    return (all, false);
                }

                foreach (var item in array)
                {
                    if (item is JsonObject contract)
                    {
                        all.Add(contract);
                    }
                }
            }
        }

        // Hitting the page cap means the listing was truncated, which is equivalent to
        // an incomplete fetch: the tail would otherwise be treated as gone.
        return (all, totalPages <= MaxPages);
    }

    private (int Written, int Removed) SaveRegion(int regionId, List<JsonObject> contracts, string marker)
    {
        using var scope = _database.Acquire(DatabaseAlias.Market);
        using var transaction = scope.Connection.BeginTransaction();
        var written = 0;

        foreach (var contract in contracts)
        {
            var id = Long(contract, "contract_id");
            if (id <= 0)
            {
                continue;
            }

            using var command = scope.CreateCommand("""
                INSERT INTO mkt.public_contracts
                    (contract_id, region_id, type, title, price, buyout, reward, collateral,
                     volume, days_to_complete, issuer_id, issuer_corporation_id,
                     date_issued, date_expired, start_location_id, end_location_id,
                     for_corporation, fetch_time)
                VALUES ($id, $region, $type, $title, $price, $buyout, $reward, $collateral,
                        $volume, $days, $issuer, $corp, $issued, $expired, $start, $end,
                        $forCorp, $fetch)
                ON CONFLICT(contract_id) DO UPDATE SET
                    region_id = excluded.region_id,
                    type = excluded.type,
                    title = excluded.title,
                    price = excluded.price,
                    buyout = excluded.buyout,
                    reward = excluded.reward,
                    collateral = excluded.collateral,
                    volume = excluded.volume,
                    days_to_complete = excluded.days_to_complete,
                    issuer_id = excluded.issuer_id,
                    issuer_corporation_id = excluded.issuer_corporation_id,
                    date_issued = excluded.date_issued,
                    date_expired = excluded.date_expired,
                    start_location_id = excluded.start_location_id,
                    end_location_id = excluded.end_location_id,
                    for_corporation = excluded.for_corporation,
                    fetch_time = excluded.fetch_time
                """);
            command.Parameters.AddWithValue("$id", id);
            command.Parameters.AddWithValue("$region", regionId);
            command.Parameters.AddWithValue("$type", Text(contract, "type"));
            command.Parameters.AddWithValue("$title", Text(contract, "title"));
            command.Parameters.AddWithValue("$price", Number(contract, "price"));
            command.Parameters.AddWithValue("$buyout", Number(contract, "buyout"));
            command.Parameters.AddWithValue("$reward", Number(contract, "reward"));
            command.Parameters.AddWithValue("$collateral", Number(contract, "collateral"));
            command.Parameters.AddWithValue("$volume", Number(contract, "volume"));
            command.Parameters.AddWithValue("$days", Long(contract, "days_to_complete"));
            command.Parameters.AddWithValue("$issuer", Long(contract, "issuer_id"));
            command.Parameters.AddWithValue("$corp", Long(contract, "issuer_corporation_id"));
            command.Parameters.AddWithValue("$issued", Text(contract, "date_issued"));
            command.Parameters.AddWithValue("$expired", Text(contract, "date_expired"));
            command.Parameters.AddWithValue("$start", Long(contract, "start_location_id"));
            command.Parameters.AddWithValue("$end", Long(contract, "end_location_id"));
            command.Parameters.AddWithValue("$forCorp", Bool(contract, "for_corporation") ? 1 : 0);
            command.Parameters.AddWithValue("$fetch", marker);
            written += command.ExecuteNonQuery();
        }

        // Delete only after inserting: every contract still live now carries this run's
        // marker, so anything left with an older marker genuinely vanished. Reversing the
        // order would empty the region before the new rows land.
        int removed;
        using (var delete = scope.CreateCommand(
            "DELETE FROM mkt.public_contracts WHERE region_id = $region AND "
            + "(fetch_time IS NULL OR fetch_time <> $marker)"))
        {
            delete.Parameters.AddWithValue("$region", regionId);
            delete.Parameters.AddWithValue("$marker", marker);
            removed = delete.ExecuteNonQuery();
        }

        transaction.Commit();
        return (written, removed);
    }

    private static string Text(JsonObject row, string key)
        => row[key] is JsonValue value && value.TryGetValue<string>(out var text) ? text : string.Empty;

    private static double Number(JsonObject row, string key)
        => row[key] is JsonValue value && value.TryGetValue<double>(out var number) ? number : 0;

    private static long Long(JsonObject row, string key)
        => row[key] is JsonValue value && value.TryGetValue<long>(out var number) ? number : 0;

    private static bool Bool(JsonObject row, string key)
        => row[key] is JsonValue value && value.TryGetValue<bool>(out var flag) && flag;
}
