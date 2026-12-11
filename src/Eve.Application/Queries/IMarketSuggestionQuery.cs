namespace Eve.Application.Queries;

/// <summary>One item suggestion entry for search popups.</summary>
/// <param name="TypeId">Item type id.</param>
/// <param name="Name">Item display name.</param>
/// <param name="CategoryName">Optional market group / category name.</param>
/// <param name="IsHistory">Whether the entry came from recent search history.</param>
public sealed record ItemSuggestionRow(int TypeId, string Name, string? CategoryName, bool IsHistory);

/// <summary>Provides instant item search suggestions and recent history tracking.</summary>
public interface IMarketSuggestionQuery
{
    /// <summary>Suggest items matching <paramref name="query"/>.</summary>
    /// <param name="query">Search text; empty returns recent history.</param>
    /// <param name="limit">Maximum rows to return.</param>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>Matching suggestion rows.</returns>
    Task<IReadOnlyList<ItemSuggestionRow>> SuggestAsync(string query, int limit = 20, CancellationToken ct = default);

    /// <summary>Record an item into recent search history.</summary>
    /// <param name="typeId">Item type id.</param>
    /// <param name="name">Item name.</param>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>A task representing the asynchronous operation.</returns>
    Task RecordHistoryAsync(int typeId, string name, CancellationToken ct = default);
}
