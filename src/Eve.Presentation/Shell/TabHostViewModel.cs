using CommunityToolkit.Mvvm.ComponentModel;

namespace Eve.Presentation.Shell;

/// <summary>One tab of a merged page.</summary>
/// <param name="Title">Tab header text.</param>
/// <param name="Page">View model rendered inside the tab.</param>
/// <param name="OnActivate">Runs the first time this tab is shown; null when the page loads itself.</param>
/// <remarks>
/// <para>
/// v1 reaches several pages from buttons on a parent page rather than from the navigation
/// bar -- the cart from trade, assets and blueprints from storage. v2 split them into
/// top-level entries. This type puts them back without duplicating any view: the child view
/// models and their DataTemplates are reused unchanged.
/// </para>
/// <para>
/// <paramref name="OnActivate"/> is an explicit delegate instead of reflection or an
/// interface: the hosts differ in what they need to do on first show, and a delegate keeps
/// that visible at the call site.
/// </para>
/// </remarks>
public sealed record PageTab(string Title, ViewModelBase Page, Action? OnActivate = null);

/// <summary>A page made of several tabs.</summary>
/// <remarks>
/// Loads each tab lazily. Switching back and forth never re-runs the loader, because the
/// queries behind these pages are the slowest in the application.
/// </remarks>
public sealed partial class TabHostViewModel : ViewModelBase
{
    /// <summary>Tabs, in display order.</summary>
    public IReadOnlyList<PageTab> Tabs { get; }

    /// <summary>Index of the visible tab.</summary>
    [ObservableProperty]
    public partial int SelectedIndex { get; set; }

    /// <summary>Create the page.</summary>
    /// <param name="tabs">Tabs, in display order.</param>
    public TabHostViewModel(params PageTab[] tabs)
    {
        ArgumentNullException.ThrowIfNull(tabs);

        if (tabs.Length == 0)
        {
            throw new ArgumentException("页面至少需要一个页签", nameof(tabs));
        }

        Tabs = tabs;
    }

    /// <summary>Tab headers, bound by the view.</summary>
    public IReadOnlyList<string> Titles => Tabs.Select(tab => tab.Title).ToList();

    /// <summary>The view model currently shown.</summary>
    /// <remarks>Computed so it can never fall out of step with <see cref="SelectedIndex"/>.</remarks>
    public ViewModelBase Current =>
        SelectedIndex >= 0 && SelectedIndex < Tabs.Count ? Tabs[SelectedIndex].Page : Tabs[0].Page;

    private readonly HashSet<PageTab> _activated = [];

    /// <summary>Load the visible tab if it has not been shown yet.</summary>
    /// <remarks>Side effect: runs the tab's loader once.</remarks>
    public void EnsureLoaded()
    {
        var tab = Tabs[Math.Clamp(SelectedIndex, 0, Tabs.Count - 1)];
        if (tab.OnActivate is { } activate && _activated.Add(tab))
        {
            activate();
        }
    }

    partial void OnSelectedIndexChanged(int value)
    {
        // Re-raise so the content host swaps; the loader is idempotent per tab.
        OnPropertyChanged(nameof(Current));
        EnsureLoaded();
    }
}