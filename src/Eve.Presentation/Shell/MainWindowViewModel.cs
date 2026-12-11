using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Presentation.Chat;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Services;
using Eve.Presentation.Settings;

namespace Eve.Presentation.Shell;

/// <summary>主窗 ViewModel：导航状态与状态栏；页面内容由 SelectedNavigation.Page 提供。</summary>
public sealed partial class MainWindowViewModel : ViewModelBase
{
    private readonly Eve.Application.Ai.Tools.IMarketSnapshotClock? _clock;
    private readonly Eve.Application.Market.IPriceRefreshService? _priceRefresh;
    private readonly Eve.Application.Settings.IAppSettingsStore? _settingsStore;
    private readonly IDialogService? _dialogs;

    public MainWindowViewModel(
        IReadOnlyList<NavigationItem> navigationItems,
        string? initialKey = null,
        Eve.Application.Ai.Tools.IMarketSnapshotClock? clock = null,
        ViewModelBase? chatPage = null,
        ViewModelBase? settingsPage = null,
        ViewModelBase? hangarPage = null,
        ViewModelBase? characterPage = null,
        Eve.Application.Market.IPriceRefreshService? priceRefresh = null,
        Eve.Application.Settings.IAppSettingsStore? settingsStore = null,
        int esiCharacterCount = 0,
        IDialogService? dialogs = null)
    {
        ArgumentNullException.ThrowIfNull(navigationItems);

        _clock = clock;
        _priceRefresh = priceRefresh;
        _settingsStore = settingsStore;
        _dialogs = dialogs;
        ChatPage = chatPage;
        SettingsPage = settingsPage;
        HangarPage = hangarPage;
        CharacterPage = characterPage;
        EsiCharacterCount = esiCharacterCount;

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

    /// <summary>Open or close the AI assistant tool window (or drawer fallback).</summary>
    [RelayCommand]
    private void ToggleAiDrawer()
    {
        if (_dialogs is not null && ChatPage is ChatViewModel chatVm)
        {
            _dialogs.ShowToolWindow("ai_assistant", chatVm, topmost: false);
            return;
        }

        IsAiDrawerOpen = !IsAiDrawerOpen;
    }

    /// <summary>Open a bottom-bar modal dialog when registered, or fall back to the bottom panel.</summary>
    [RelayCommand]
    private async Task OpenBottomDialogAsync(string? kind)
    {
        if (_dialogs is not null)
        {
            switch (kind)
            {
                case "hangar":
                    if (HangarPage is HangarManagerViewModel hangarVm)
                    {
                        await _dialogs.ShowCustomAsync<HangarManagerViewModel, bool?>(hangarVm).ConfigureAwait(true);
                        return;
                    }
                    break;
                case "character":
                    if (CharacterPage is CharacterManagerViewModel charVm)
                    {
                        await _dialogs.ShowCustomAsync<CharacterManagerViewModel, bool?>(charVm).ConfigureAwait(true);
                        return;
                    }
                    break;
                case "system":
                    if (SettingsPage is SettingsViewModel settingsVm)
                    {
                        await _dialogs.ShowCustomAsync<SettingsViewModel, bool?>(settingsVm).ConfigureAwait(true);
                        return;
                    }
                    break;
            }
        }

        OpenBottomPanel(kind switch
        {
            "hangar" => HangarPage,
            "character" => CharacterPage,
            "system" => SettingsPage,
            _ => null,
        });
    }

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
    /// <summary>Available global price hub/region sources.</summary>
    public IReadOnlyList<string> PriceSources { get; } = ["吉他 (Jita)", "艾玛 (Amarr)", "多迪谢 (Dodixie)", "伦斯 (Rens)", "赫克 (Hek)"];

    /// <summary>Selected global price source.</summary>
    [ObservableProperty]
    public partial string SelectedPriceSource { get; set; } = "吉他 (Jita)";

    /// <summary>Whether automatic market price updates are enabled.</summary>
    [ObservableProperty]
    public partial bool AutoUpdateEnabled { get; set; }

    /// <summary>Whether a global price refresh is currently running.</summary>
    [ObservableProperty]
    public partial bool IsRefreshingPrices { get; set; }

    /// <summary>Whether the dark theme is active.</summary>
    [ObservableProperty]
    public partial bool IsDarkTheme { get; set; } = true;

    /// <summary>Theme label shown in the top bar.</summary>
    public string ThemeLabel => IsDarkTheme ? "深色" : "浅色";

    /// <summary>Number of authorized ESI characters.</summary>
    [ObservableProperty]
    public partial int EsiCharacterCount { get; set; }

    /// <summary>Whether local databases are ready.</summary>
    [ObservableProperty]
    public partial bool DatabaseReady { get; set; } = true;

    /// <summary>Whether a background task is active.</summary>
    [ObservableProperty]
    public partial bool IsBackgroundBusy { get; set; }

    /// <summary>Background task progress text.</summary>
    [ObservableProperty]
    public partial string BackgroundProgressText { get; set; } = string.Empty;

    partial void OnIsDarkThemeChanged(bool value) => OnPropertyChanged(nameof(ThemeLabel));

    /// <summary>Toggle between dark and light themes.</summary>
    [RelayCommand]
    private void ToggleTheme()
    {
        IsDarkTheme = !IsDarkTheme;
        StatusText = IsDarkTheme ? "已切换至深色主题" : "已切换至浅色主题";
    }

    /// <summary>Toggle automatic price updates.</summary>
    [RelayCommand]
    private void ToggleAutoUpdate()
    {
        AutoUpdateEnabled = !AutoUpdateEnabled;
        StatusText = AutoUpdateEnabled ? "已开启自动更新价格" : "已关闭自动更新价格";
    }

    /// <summary>Refresh global market prices from ESI.</summary>
    [RelayCommand]
    private async Task RefreshPricesAsync()
    {
        if (IsRefreshingPrices)
        {
            return;
        }

        if (_priceRefresh is null)
        {
            StatusText = "价格刷新服务未就绪";
            return;
        }

        IsRefreshingPrices = true;
        IsBackgroundBusy = true;
        BackgroundProgressText = $"正在刷新 {SelectedPriceSource} 行情...";
        StatusText = BackgroundProgressText;

        try
        {
            await _priceRefresh.RefreshAsync().ConfigureAwait(true);
            await LoadMarketAsOfAsync().ConfigureAwait(true);
            StatusText = $"已完成 {SelectedPriceSource} 价格刷新";
        }
        catch (Exception ex) when (ex is InvalidOperationException or HttpRequestException or TimeoutException)
        {
            StatusText = $"价格刷新失败：{ex.Message}";
        }
        finally
        {
            IsRefreshingPrices = false;
            IsBackgroundBusy = false;
            BackgroundProgressText = string.Empty;
        }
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
