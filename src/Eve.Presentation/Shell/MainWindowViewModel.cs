using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace Eve.Presentation.Shell;

/// <summary>主窗 ViewModel：导航状态与状态栏；页面内容由 SelectedNavigation.Page 提供。</summary>
public sealed partial class MainWindowViewModel : ViewModelBase
{
    private readonly Eve.Application.Ai.Tools.IMarketSnapshotClock? _clock;

    public MainWindowViewModel(
        IReadOnlyList<NavigationItem> navigationItems,
        string? initialKey = null,
        Eve.Application.Ai.Tools.IMarketSnapshotClock? clock = null,
        ViewModelBase? chatPage = null,
        ViewModelBase? settingsPage = null,
        ViewModelBase? hangarPage = null,
        ViewModelBase? characterPage = null)
    {
        ArgumentNullException.ThrowIfNull(navigationItems);

        _clock = clock;
        ChatPage = chatPage;
        SettingsPage = settingsPage;
        HangarPage = hangarPage;
        CharacterPage = characterPage;

        // Read synchronously here rather than on a window event: `Opened` can fire before
        // the DataContext is attached, in which case the footer silently stays "unknown".
        // The query is a single indexed MAX() and runs once at startup.
        if (_clock is not null)
        {
            try
            {
                _marketAsOf = _clock.GetAsOfAsync().GetAwaiter().GetResult();
            }
            catch (InvalidOperationException)
            {
                _marketAsOf = null;
            }
        }

        NavigationItems = navigationItems;
        var wantedKey = MapLegacyPageKey(initialKey);
        var initial = navigationItems.Count > 0 && wantedKey is not null
            ? navigationItems.FirstOrDefault(item => item.Key == wantedKey) ?? navigationItems[0]
            : navigationItems.Count > 0 ? navigationItems[0] : null;

        SelectedNavigation = initial;
    }


    /// <summary>AI assistant page, shown in the right-hand drawer.</summary>
    /// <remarks>
    /// v1 keeps the assistant in an overlay rather than a page, so it can be opened while
    /// looking at a blueprint or a contract without losing that context. A navigation entry
    /// navigates away from what you were reading, which is the opposite of the intent.
    /// </remarks>
    public ViewModelBase? ChatPage { get; }

    /// <summary>Settings page, shown from the bottom bar.</summary>
    public ViewModelBase? SettingsPage { get; }

    /// <summary>Hangar settings page, shown from the bottom bar.</summary>
    public ViewModelBase? HangarPage { get; }

    /// <summary>Character settings page, shown from the bottom bar.</summary>
    public ViewModelBase? CharacterPage { get; }

    /// <summary>Whether the AI drawer is open.</summary>
    [ObservableProperty]
    public partial bool IsAiDrawerOpen { get; set; }

    /// <summary>Whether the bottom-panel page is open.</summary>
    [ObservableProperty]
    public partial bool IsBottomPanelOpen { get; set; }

    /// <summary>The page shown in the bottom panel.</summary>
    [ObservableProperty]
    public partial ViewModelBase? BottomPanelPage { get; set; }

    /// <summary>Open or close the AI drawer.</summary>
    [RelayCommand]
    private void ToggleAiDrawer() => IsAiDrawerOpen = !IsAiDrawerOpen;

    /// <summary>Open a bottom-bar page, or close the panel when it is already showing.</summary>
    /// <param name="page">Page to show; null closes the panel.</param>
    /// <remarks>
    /// Used by the three bottom buttons. Passing the currently shown page toggles it off,
    /// which is what a second click on the same button should do.
    /// </remarks>
    [RelayCommand]
    private void OpenBottomPanel(ViewModelBase? page)
    {
        if (page is null)
        {
            IsBottomPanelOpen = false;
            BottomPanelPage = null;
            return;
        }

        if (ReferenceEquals(BottomPanelPage, page) && IsBottomPanelOpen)
        {
            IsBottomPanelOpen = false;
            BottomPanelPage = null;
            return;
        }

        BottomPanelPage = page;
        IsBottomPanelOpen = true;
    }
    public static string Title => "EVE 商人助手";

    public static string Subtitle => "v2 骨架 · C# + Avalonia";

    public static string Badge => "深色 · EVE 夜航";

    public IReadOnlyList<NavigationItem> NavigationItems { get; }

    [ObservableProperty]
    public partial NavigationItem? SelectedNavigation { get; set; }

    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪";

    /// <summary>Status-bar right side: font/theme note plus how fresh the prices are.</summary>
    /// <remarks>
    /// The price snapshot is shown on every page rather than only on the movers board.
    /// Measured on this machine the snapshot was ten days old, so an arbitrage scan or a
    /// procurement total computed from it describes the market of ten days ago -- and a
    /// user who cannot see that has no reason to doubt the number.
    /// </remarks>
    public string FooterText => _marketAsOf is { Length: > 0 } asOf
        ? $"价格快照：{asOf} · 字体：Segoe UI Variable / Microsoft YaHei UI"
        : "价格快照：未知 · 字体：Segoe UI Variable / Microsoft YaHei UI";

    [ObservableProperty]
    public partial string? MarketAsOf { get; set; }

    private string? _marketAsOf;

    partial void OnMarketAsOfChanged(string? value)
    {
        _marketAsOf = value;
        OnPropertyChanged(nameof(FooterText));
    }

    /// <summary>Load the price snapshot time for the status bar.</summary>
    /// <returns>A task that completes when the value is applied.</returns>
    /// <remarks>Best effort: a failure leaves the footer saying the time is unknown.</remarks>
    public async Task LoadMarketAsOfAsync()
    {
        if (_clock is null)
        {
            return;
        }

        try
        {
            MarketAsOf = await _clock.GetAsOfAsync().ConfigureAwait(true);
        }
        catch (InvalidOperationException)
        {
            // The timestamp is a convenience; never let it break the window.
            MarketAsOf = null;
        }
    }

    partial void OnSelectedNavigationChanged(NavigationItem? value)
    {
        StatusText = value is null ? "就绪" : $"已切换到「{value.Title}」";
    }

    /// <summary>Map a page key that no longer exists onto its replacement.</summary>
    /// <param name="pageKey">Previously stored key.</param>
    /// <returns>The key to use, or the input unchanged.</returns>
    /// <remarks>
    /// The industry page used to be three navigation entries (plans / startable / gantt).
    /// A session that saved one of those keys would otherwise open the item browser, which
    /// looks like the app forgot where you were rather than like a rename.
    /// </remarks>
    private static string? MapLegacyPageKey(string? pageKey) => pageKey switch
    {
        "plans" or "startable" or "gantt" => "industry",
        _ => pageKey,
    };
}
