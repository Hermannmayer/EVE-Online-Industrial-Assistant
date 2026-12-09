using System.Globalization;
using Eve.Application.Queries;
using Eve.Domain.Analytics;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>Market movers query (SQLite).</summary>
/// <remarks>Reads mkt and ref; writes nothing.</remarks>
public sealed class SqliteMoverQuery : IMoverQuery
{
    private readonly EveDatabase _database;
    private readonly TimeProvider _clock;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database.</param>
    /// <param name="clock">Clock, for the window end date.</param>
    public SqliteMoverQuery(EveDatabase database, TimeProvider? clock = null)
    {
        _database = database;
        _clock = clock ?? TimeProvider.System;
    }

    /// <inheritdoc />
    public MoverBoard List(
        int days = 3,
        int limit = 50,
        int regionId = 10000002,
        bool qualifiedOnly = false)
    {
        var window = Math.Max(1, days);
        var today = DateOnly.FromDateTime(_clock.GetUtcNow().UtcDateTime);

        // Fetch both windows plus the 30-day admission span in one pass. The domain
        // needs the raw daily rows because the window price is a weighted median, and a
        // SQL VWAP would be wrecked by a single abnormal day.
        var scanStart = today.AddDays(-(MarketMovers.AdmissionDays - 1)).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        var scanEnd = today.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market, DatabaseAlias.Ref);

        if (!TableExists(scope, "price_history"))
        {
            // Never fetched any history: no board rather than an error.
            return new MoverBoard([], null, null);
        }

        var newest = NewestDate(scope, regionId);
        var staleDays = newest is null ? (int?)null : today.DayNumber - DateOnly.ParseExact(newest, "yyyy-MM-dd", CultureInfo.InvariantCulture).DayNumber;

        var history = LoadHistory(scope, regionId, scanStart, scanEnd);
        var anchor = today;
        var movers = MarketMovers.Compute(history, today, window, limit, qualifiedOnly);

        // The window is anchored on today, which is right when data is current. When the
        // newest row is older, that window is simply empty and an empty board cannot be
        // told apart from a quiet market. Re-run against the newest day that has data.
        var anchorText = (string?)null;
        if (movers.Count == 0 && newest is not null)
        {
            anchor = DateOnly.ParseExact(newest, "yyyy-MM-dd", CultureInfo.InvariantCulture);
            if (anchor != today)
            {
                anchorText = newest;
                movers = MarketMovers.Compute(history, anchor, window, limit, qualifiedOnly);
            }
        }

        if (movers.Count == 0)
        {
            return new MoverBoard([], newest, staleDays, anchorText);
        }

        var names = LoadNames(scope, movers.Select(m => m.TypeId).ToList());
        var rows = movers
            .Select(m => new MoverRow(
                m.TypeId,
                names.TryGetValue(m.TypeId, out var name)
                    ? name
                    : m.TypeId.ToString(CultureInfo.InvariantCulture),
                m.Price,
                m.ChangePercent,
                m.Volume,
                m.VolumeRatio,
                m.Extreme))
            .ToList();

        return new MoverBoard(rows, newest, staleDays, anchorText);
    }

    private static string? NewestDate(EveConnectionScope scope, int regionId)
    {
        using var command = scope.CreateCommand(
            "SELECT MAX(date) FROM mkt.price_history WHERE region_id = $region");
        command.Parameters.AddWithValue("$region", regionId);
        return command.ExecuteScalar() as string;
    }

    private static bool TableExists(EveConnectionScope scope, string table)
    {
        using var command = scope.CreateCommand(
            "SELECT 1 FROM mkt.sqlite_master WHERE type = 'table' AND name = $name");
        command.Parameters.AddWithValue("$name", table);
        return command.ExecuteScalar() is not null;
    }

    private static Dictionary<int, IReadOnlyList<MoverDay>> LoadHistory(
        EveConnectionScope scope,
        int regionId,
        string start,
        string end)
    {
        using var command = scope.CreateCommand("""
            SELECT type_id, date, average, volume FROM mkt.price_history
            WHERE region_id = $region AND date BETWEEN $start AND $end
            ORDER BY type_id, date
            """);
        command.Parameters.AddWithValue("$region", regionId);
        command.Parameters.AddWithValue("$start", start);
        command.Parameters.AddWithValue("$end", end);

        var byType = new Dictionary<int, List<MoverDay>>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            var typeId = reader.GetInt32(0);
            if (!byType.TryGetValue(typeId, out var rows))
            {
                rows = [];
                byType[typeId] = rows;
            }

            rows.Add(new MoverDay(
                reader.IsDBNull(1) ? string.Empty : reader.GetString(1),
                reader.IsDBNull(2) ? 0 : reader.GetDouble(2),
                reader.IsDBNull(3) ? 0 : reader.GetDouble(3)));
        }

        // The domain takes readonly lists; wrap once rather than cast per lookup.
        return byType.ToDictionary(
            pair => pair.Key,
            pair => (IReadOnlyList<MoverDay>)pair.Value);
    }

    private static Dictionary<int, string> LoadNames(EveConnectionScope scope, List<int> typeIds)
    {
        var result = new Dictionary<int, string>();
        foreach (var chunk in Chunk(typeIds, 400))
        {
            var placeholders = string.Join(",", chunk.Select((_, i) => "$t" + i));
            using var command = scope.CreateCommand(
                $"SELECT type_id, COALESCE(NULLIF(zh_name, ''), en_name) FROM ref.item WHERE type_id IN ({placeholders})");
            for (var i = 0; i < chunk.Count; i++)
            {
                command.Parameters.AddWithValue("$t" + i, chunk[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                if (!reader.IsDBNull(1))
                {
                    result[reader.GetInt32(0)] = reader.GetString(1);
                }
            }
        }

        return result;
    }

    private static IEnumerable<List<int>> Chunk(List<int> source, int size)
    {
        for (var i = 0; i < source.Count; i += size)
        {
            yield return source.GetRange(i, Math.Min(size, source.Count - i));
        }
    }
}