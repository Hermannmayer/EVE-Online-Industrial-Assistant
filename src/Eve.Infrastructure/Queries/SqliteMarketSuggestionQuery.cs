using Eve.Application.Queries;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>Queries <c>ref.item</c> for item suggestions and keeps recent history in memory.</summary>
/// <param name="database">Connection factory.</param>
public sealed class SqliteMarketSuggestionQuery(EveDatabase database) : IMarketSuggestionQuery
{
    private const int MaxHistory = 30;
    private readonly object _gate = new();
    private readonly List<ItemSuggestionRow> _history = [];

    /// <inheritdoc />
    public Task<IReadOnlyList<ItemSuggestionRow>> SuggestAsync(string query, int limit = 20, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        var cap = Math.Clamp(limit, 1, 100);
        var needle = (query ?? string.Empty).Trim();

        if (needle.Length == 0)
        {
            lock (_gate)
            {
                return Task.FromResult<IReadOnlyList<ItemSuggestionRow>>(_history.Take(cap).ToList());
            }
        }

        var results = new List<ItemSuggestionRow>();
        try
        {
            using var scope = database.AcquireReadOnly(DatabaseAlias.Ref);
            using var command = scope.CreateCommand(
                "SELECT type_id, COALESCE(type_name, ''), market_group_name " +
                "FROM ref.item " +
                "WHERE published = 1 AND type_name LIKE $needle " +
                "ORDER BY LENGTH(type_name), type_name LIMIT $limit");
            command.Parameters.AddWithValue("$needle", $"%{needle}%");
            command.Parameters.AddWithValue("$limit", cap);

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                results.Add(new ItemSuggestionRow(
                    reader.GetInt32(0),
                    reader.GetString(1),
                    reader.IsDBNull(2) ? null : reader.GetString(2),
                    IsHistory: false));
            }
        }
        catch (SqliteException)
        {
            lock (_gate)
            {
                results.AddRange(_history
                    .Where(h => h.Name.Contains(needle, StringComparison.CurrentCultureIgnoreCase))
                    .Take(cap));
            }
        }

        return Task.FromResult<IReadOnlyList<ItemSuggestionRow>>(results);
    }

    /// <inheritdoc />
    public Task RecordHistoryAsync(int typeId, string name, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        if (typeId <= 0 || string.IsNullOrWhiteSpace(name))
        {
            return Task.CompletedTask;
        }

        lock (_gate)
        {
            _history.RemoveAll(h => h.TypeId == typeId);
            _history.Insert(0, new ItemSuggestionRow(typeId, name, null, IsHistory: true));
            if (_history.Count > MaxHistory)
            {
                _history.RemoveRange(MaxHistory, _history.Count - MaxHistory);
            }
        }

        return Task.CompletedTask;
    }
}
