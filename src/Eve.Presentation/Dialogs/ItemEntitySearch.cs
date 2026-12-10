using Eve.Application.Queries;

namespace Eve.Presentation.Dialogs;

/// <summary>Turns the item query into a search delegate for <see cref="EntitySearchViewModel"/>.</summary>
/// <remarks>
/// <para>
/// Kept next to the dialog rather than in the query layer: the query returns
/// <see cref="ItemSummary"/>, and only the dialog needs the two-column shape. Putting the
/// mapping in the query would tie the query to a UI concern.
/// </para>
/// <para>
/// The detail line shows the category and the English name, because Chinese item names
/// collide often enough (the same word for a blueprint and its product) that the extra
/// context is what tells them apart.
/// </para>
/// </remarks>
public static class ItemEntitySearch
{
    /// <summary>How many hits a picker shows.</summary>
    /// <remarks>
    /// 60 is enough to scroll and small enough to stay instant; a picker showing thousands
    /// is not more useful, it is just slower.
    /// </remarks>
    public const int Limit = 60;

    /// <summary>Build the search delegate for the item table.</summary>
    /// <param name="query">Item query; null yields a delegate that finds nothing.</param>
    /// <returns>A keyword-to-hits function.</returns>
    public static Func<string, IReadOnlyList<EntityRow>> Create(IItemQuery? query)
    {
        if (query is null)
        {
            return _ => [];
        }

        return keyword =>
        {
            var name = string.IsNullOrWhiteSpace(keyword) ? null : keyword.Trim();
            return
            [
                .. query.SearchByName(name, Limit).Select(item => new EntityRow(
                    item.TypeId,
                    item.ZhName ?? item.EnName ?? $"#{item.TypeId}",
                    string.Join(
                        " · ",
                        new[] { item.ZhCategoryName, item.EnName }
                            .Where(part => !string.IsNullOrWhiteSpace(part))))),
            ];
        };
    }
}