using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;

namespace Eve.Presentation.Dialogs;

/// <summary>One search hit.</summary>
/// <param name="Id">The identifier the caller wants back.</param>
/// <param name="Name">Display name.</param>
/// <param name="Detail">Secondary text, usually a category or an English name.</param>
public sealed record EntityRow(int Id, string Name, string Detail);

/// <summary>A dialog that picks one entity out of a search.</summary>
/// <remarks>
/// <para>
/// Stands in for v1's <c>ItemSearchDialog</c> and <c>SystemSearchDialog</c>. The search itself
/// is injected as a delegate so the window knows nothing about SQL or about which table it is
/// searching: the same window serves items, systems and anything else with a name and an id.
/// </para>
/// <para>
/// Typing does not search until the caller decides to: the window debounces, because a
/// keystroke-per-query search on a 40,000-row item table is slow enough to feel broken.
/// </para>
/// </remarks>
public sealed partial class EntitySearchViewModel : ViewModelBase
{
    private readonly Func<string, IReadOnlyList<EntityRow>> _search;

    /// <summary>Create the model.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="prompt">What is being picked.</param>
    /// <param name="search">Search function: keyword in, hits out.</param>
    /// <param name="initialKeyword">Starting keyword.</param>
    public EntitySearchViewModel(
        string title,
        string prompt,
        Func<string, IReadOnlyList<EntityRow>> search,
        string initialKeyword = "")
    {
        ArgumentNullException.ThrowIfNull(search);
        Title = title;
        Prompt = prompt;
        _search = search;
        Keyword = initialKeyword;
    }

    /// <summary>Window title.</summary>
    public string Title { get; }

    /// <summary>What the user is picking.</summary>
    public string Prompt { get; }

    /// <summary>Current hits.</summary>
    public ObservableCollection<EntityRow> Results { get; } = [];

    /// <summary>The keyword being typed.</summary>
    [ObservableProperty]
    public partial string Keyword { get; set; } = string.Empty;

    /// <summary>The highlighted hit; null when nothing is selected.</summary>
    [ObservableProperty]
    public partial EntityRow? Selected { get; set; }

    /// <summary>Result count or the reason nothing came back.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Run the search for the current keyword.</summary>
    /// <returns>True when there is at least one hit.</returns>
    /// <remarks>
    /// An empty keyword searches with no filter, which is what v1 did and what users expect
    /// from a picker: opening it shows everything rather than an empty list.
    /// </remarks>
    public bool RunSearch()
    {
        Results.Clear();

        IReadOnlyList<EntityRow> hits;
        try
        {
            hits = _search(Keyword ?? string.Empty);
        }
        catch (InvalidOperationException ex)
        {
            StatusText = "搜索失败：" + ex.Message;
            return false;
        }

        foreach (var hit in hits)
        {
            Results.Add(hit);
        }

        Selected = Results.FirstOrDefault();
        StatusText = Results.Count == 0
            ? "没有匹配项。换个关键字试试。"
            : $"{Results.Count} 条匹配";

        return Results.Count > 0;
    }

    /// <summary>The row the caller should act on.</summary>
    /// <returns>The selected row, or null when nothing is selected.</returns>
    public EntityRow? Accept() => Selected;
}