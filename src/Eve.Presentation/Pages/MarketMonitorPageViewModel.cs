using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Market;
using Eve.Domain.Market;
using Eve.Presentation.Chain;
using Eve.Presentation.Pulse;
using Eve.Presentation.Watchlist;

namespace Eve.Presentation.Pages;

/// <summary>Summary card for one of the 5 MER market indices.</summary>
/// <param name="Code">Stable index code.</param>
/// <param name="Title">Display title.</param>
/// <param name="ValueText">Latest index level.</param>
/// <param name="ChangeText">Period change text.</param>
/// <param name="Description">Basket description shown in tooltip.</param>
/// <param name="IsPicked">Whether this card is currently selected.</param>
public sealed record MerIndexCardViewModel(
    string Code,
    string Title,
    string ValueText,
    string ChangeText,
    string Description,
    bool IsPicked = false);

/// <summary>ViewModel for Page 5: 市场监控 (MarketMonitorPage).</summary>
public sealed partial class MarketMonitorPageViewModel : ViewModelBase
{
    private readonly IMarketIndexService? _indexService;

    /// <summary>Creates the market monitor page ViewModel.</summary>
    /// <param name="pulse">Market pulse ViewModel.</param>
    /// <param name="watchlist">Watchlist ViewModel.</param>
    /// <param name="chain">BOM cost transmission chain ViewModel.</param>
    /// <param name="indexService">Optional MER 5-index engine.</param>
    public MarketMonitorPageViewModel(
        PulseViewModel pulse,
        WatchlistViewModel watchlist,
        ChainViewModel chain,
        IMarketIndexService? indexService = null)
    {
        ArgumentNullException.ThrowIfNull(pulse);
        ArgumentNullException.ThrowIfNull(watchlist);
        ArgumentNullException.ThrowIfNull(chain);

        Pulse = pulse;
        Watchlist = watchlist;
        Chain = chain;
        _indexService = indexService;

        IndexCards =
        [
            new("MINERAL", "MPI 矿物指数", "100.00", "—", "8 种基础矿物成交额加权指数"),
            new("SALVAGE_PI", "PPPI 初级生产", "100.00", "—", "矿石、月矿、行星产物与发明材料"),
            new("MOON_REACT", "SPPI 次级制造", "100.00", "—", "T2 组件、打捞物、蓝图与增效体"),
            new("T2_SHIP", "CPI 终端消费", "100.00", "—", "舰船、装备、弹药等成品篮子"),
            new("PLEX_INJECTOR", "PLEX 锚定", "100.00", "—", "Global PLEX Market (19000001) 价格指数"),
        ];
    }

    /// <summary>Market pulse child ViewModel.</summary>
    public PulseViewModel Pulse { get; }

    /// <summary>Watchlist child ViewModel.</summary>
    public WatchlistViewModel Watchlist { get; }

    /// <summary>BOM cost transmission chain ViewModel (rendered inside 560px drawer).</summary>
    public ChainViewModel Chain { get; }

    /// <summary>5 MER index cards.</summary>
    public ObservableCollection<MerIndexCardViewModel> IndexCards { get; }

    /// <summary>Active top-level segment: 0 = 大盘, 1 = 关注物品.</summary>
    [ObservableProperty]
    public partial int ActiveTabIndex { get; set; }

    /// <summary>Whether the 大盘 tab is visible.</summary>
    public bool IsPulseTab => ActiveTabIndex == 0;

    /// <summary>Whether the 关注物品 tab is visible.</summary>
    public bool IsWatchlistTab => ActiveTabIndex == 1;

    /// <summary>Whether the onboarding banner is visible (dismissible for session).</summary>
    [ObservableProperty]
    public partial bool ShowGuideBanner { get; set; } = true;

    /// <summary>Whether 7-day moving average overlay is enabled.</summary>
    [ObservableProperty]
    public partial bool ShowMovingAverage7 { get; set; } = true;

    /// <summary>Selected lookback window in days (30 / 90 / 180).</summary>
    [ObservableProperty]
    public partial int RangeDays { get; set; } = 30;

    /// <summary>Whether the 560px BOM cost transmission drawer is open.</summary>
    [ObservableProperty]
    public partial bool IsDetailDrawerOpen { get; set; }

    /// <summary>Selected watchlist card.</summary>
    [ObservableProperty]
    public partial WatchlistRowViewModel? SelectedWatchlistRow { get; set; }

    /// <summary>Alert upper price input for the selected watchlist item.</summary>
    [ObservableProperty]
    public partial string AlertHighText { get; set; } = string.Empty;

    /// <summary>Alert lower price input for the selected watchlist item.</summary>
    [ObservableProperty]
    public partial string AlertLowText { get; set; } = string.Empty;

    /// <summary>Whether index calculation is running.</summary>
    [ObservableProperty]
    public partial bool IsCalculatingIndices { get; set; }

    /// <summary>Switches to the 大盘 tab.</summary>
    [RelayCommand]
    private void SelectPulseTab()
    {
        ActiveTabIndex = 0;
        Pulse.EnsureLoaded();
    }

    /// <summary>Switches to the 关注物品 tab.</summary>
    [RelayCommand]
    private void SelectWatchlistTab()
    {
        ActiveTabIndex = 1;
        Watchlist.EnsureLoaded();
    }

    /// <summary>Dismisses the onboarding banner for this session.</summary>
    [RelayCommand]
    private void DismissGuide() => ShowGuideBanner = false;

    /// <summary>Opens the 560px BOM cost transmission drawer.</summary>
    [RelayCommand]
    private void OpenBomDrawer() => IsDetailDrawerOpen = true;

    /// <summary>Closes the 560px BOM cost transmission drawer.</summary>
    [RelayCommand]
    private void CloseBomDrawer() => IsDetailDrawerOpen = false;

    /// <summary>Sets the lookback window and refreshes indices.</summary>
    /// <param name="days">30, 90, or 180.</param>
    [RelayCommand]
    private async Task SetRangeDaysAsync(int days)
    {
        RangeDays = days;
        await RefreshIndicesAsync().ConfigureAwait(true);
    }

    /// <summary>Refreshes the 5 MER indices from local market history.</summary>
    [RelayCommand]
    public async Task RefreshIndicesAsync()
    {
        Pulse.EnsureLoaded();
        if (_indexService is null || IsCalculatingIndices)
        {
            return;
        }

        IsCalculatingIndices = true;
        try
        {
            var snapshot = await _indexService.ComputeSnapshotAsync(10000002).ConfigureAwait(true);
            for (var i = 0; i < IndexCards.Count; i++)
            {
                var card = IndexCards[i];
                var match = snapshot.Indices.FirstOrDefault(s => s.Code == card.Code);
                if (match is not null)
                {
                    IndexCards[i] = card with
                    {
                        ValueText = match.CurrentValue.ToString("N2", System.Globalization.CultureInfo.InvariantCulture),
                        ChangeText = match.ChangePct1d.ToString("+0.00;-0.00;0.00", System.Globalization.CultureInfo.InvariantCulture) + "%",
                    };
                }
            }
        }
        finally
        {
            IsCalculatingIndices = false;
        }
    }

    partial void OnActiveTabIndexChanged(int value)
    {
        OnPropertyChanged(nameof(IsPulseTab));
        OnPropertyChanged(nameof(IsWatchlistTab));
    }
}
