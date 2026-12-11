using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application;
using Eve.Application.Commands;
using Eve.Application.Market;
using Eve.Application.Queries;
using Eve.Domain.Analytics;
using Eve.Domain.Market;
using Eve.Domain.Planning;
using Eve.Presentation.Chain;
using Eve.Presentation.Pulse;
using Eve.Presentation.Services;
using Eve.Presentation.Tables;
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

/// <summary>Basket member row for Section 6 of MarketPulsePane.</summary>
public sealed record IndexBasketMemberRow(
    int TypeId,
    string Name,
    string PriceText,
    double PriceValue,
    string Change7dText,
    double Change7dValue,
    string WeightText,
    double WeightValue);

/// <summary>Lazy-loaded BOM material row inside <c>WatchlistPane</c>.</summary>
public sealed record WatchlistBomRow(string Name, string QuantityText);

/// <summary>ViewModel for Page 5: 市场监控 (MarketMonitorPage).</summary>
public sealed partial class MarketMonitorPageViewModel : ViewModelBase, Eve.Presentation.Shell.IPageLifecycle
{
    public string? UpdateStatusBar() => "市场监控 · MER 脉搏与关注列表";

    public Task OnShownAsync(CancellationToken ct = default) => RefreshIndicesAsync();

    /// <summary>切换到市场监控页时巡检关注列表预警。</summary>
    public Task TriggerPriceCheckAsync(CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        Watchlist.Reload();
        OnPropertyChanged(nameof(WatchlistCountText));
        return Task.CompletedTask;
    }
    private readonly IMarketIndexService? _indexService;
    private readonly IPriceHistoryQuery? _priceHistory;
    private readonly IItemQuery? _itemQuery;
    private readonly IPlanRepository? _planRepo;
    private readonly IChangeFeed? _changeFeed;
    private readonly IRecipeSource? _recipes;
    private readonly IDialogService? _dialogs;
    private bool _suppressWatchlistSuggest;

    /// <summary>Creates the market monitor page ViewModel.</summary>
    public MarketMonitorPageViewModel(
        PulseViewModel pulse,
        WatchlistViewModel watchlist,
        ChainViewModel chain,
        IMarketIndexService? indexService = null,
        IPriceHistoryQuery? priceHistory = null,
        IItemQuery? itemQuery = null,
        IPlanRepository? planRepo = null,
        IChangeFeed? changeFeed = null,
        IRecipeSource? recipes = null,
        IDialogService? dialogs = null)
    {
        ArgumentNullException.ThrowIfNull(pulse);
        ArgumentNullException.ThrowIfNull(watchlist);
        ArgumentNullException.ThrowIfNull(chain);

        Pulse = pulse;
        Watchlist = watchlist;
        Chain = chain;
        _indexService = indexService;
        _priceHistory = priceHistory;
        _itemQuery = itemQuery;
        _planRepo = planRepo;
        _changeFeed = changeFeed;
        _recipes = recipes;
        _dialogs = dialogs;

        IndexCards =
        [
            new("MINERAL", "MPI 矿物指数", "100.00", "—", "8 种基础矿物成交额加权指数"),
            new("SALVAGE_PI", "PPPI 初级生产", "100.00", "—", "矿石、月矿、行星产物与发明材料"),
            new("MOON_REACT", "SPPI 次级制造", "100.00", "—", "T2 组件、打捞物、蓝图与增效体"),
            new("T2_SHIP", "CPI 终端消费", "100.00", "—", "舰船、装备、弹药等成品篮子"),
            new("PLEX_INJECTOR", "PLEX 锚定", "100.00", "—", "Global PLEX Market (19000001) 价格指数"),
        ];
    }

    /// <summary>Raised when index chart data or display options change.</summary>
    public event Action? IndexChartUpdated;

    /// <summary>Raised when watchlist chart data or alert lines change.</summary>
    public event Action? WatchlistChartUpdated;

    /// <summary>90-day price history for the selected watchlist item.</summary>
    public IReadOnlyList<PriceHistoryPoint> WatchlistHistory90d { get; private set; } = [];

    /// <summary>Latest parsed high alert price for chart overlay.</summary>
    public double? WatchlistAlertHigh { get; private set; }

    /// <summary>Latest parsed low alert price for chart overlay.</summary>
    public double? WatchlistAlertLow { get; private set; }

    /// <summary>Latest computed MER index cards including 30-day series.</summary>
    public IReadOnlyList<MarketIndexCard> IndexSeries { get; private set; } = [];

    /// <summary>Currently highlighted index code.</summary>
    [ObservableProperty]
    public partial string SelectedIndexCode { get; set; } = "MINERAL";

    /// <summary>Breadth up count text (Section 5).</summary>
    [ObservableProperty]
    public partial string UpCountText { get; set; } = "0";

    /// <summary>Breadth down count text (Section 5).</summary>
    [ObservableProperty]
    public partial string DownCountText { get; set; } = "0";

    /// <summary>Basket members of the selected index (Section 6).</summary>
    public ObservableCollection<IndexBasketMemberRow> BasketMembers { get; } = [];

    /// <summary>Top 15 gainers (Section 7).</summary>
    public ObservableCollection<MoverRowViewModel> TopGainers { get; } = [];

    /// <summary>Top 15 losers (Section 8).</summary>
    public ObservableCollection<MoverRowViewModel> TopLosers { get; } = [];

    /// <summary>Columns for Section 6 basket member grid.</summary>
    public IReadOnlyList<EveGridColumnSpec> BasketColumns { get; } =
    [
        new("Icon", "图标", nameof(IndexBasketMemberRow.TypeId), nameof(IndexBasketMemberRow.TypeId), 40, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center, Kind: EveColumnKind.TypeIcon),
        new("Name", "名称", nameof(IndexBasketMemberRow.Name), nameof(IndexBasketMemberRow.Name), 150, EveColumnWidthMode.Star),
        new("Price", "现价", nameof(IndexBasketMemberRow.PriceText), nameof(IndexBasketMemberRow.PriceValue), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Change7d", "7日涨跌", nameof(IndexBasketMemberRow.Change7dText), nameof(IndexBasketMemberRow.Change7dValue), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("Weight", "权重", nameof(IndexBasketMemberRow.WeightText), nameof(IndexBasketMemberRow.WeightValue), 70, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
    ];

    /// <summary>Columns for Section 7-8 gainer/loser mover grids.</summary>
    public IReadOnlyList<EveGridColumnSpec> MoverColumns { get; } =
    [
        new("Name", "物品", nameof(MoverRowViewModel.Name), nameof(MoverRowViewModel.Name), 140, EveColumnWidthMode.Star),
        new("Price", "现价", nameof(MoverRowViewModel.PriceText), nameof(MoverRowViewModel.PriceText), 95, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
        new("Change", "涨跌幅", nameof(MoverRowViewModel.ChangeText), nameof(MoverRowViewModel.ChangeValue), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("Ratio", "量比", nameof(MoverRowViewModel.RatioText), nameof(MoverRowViewModel.RatioText), 60, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
    ];

    /// <summary>Columns for the 560px BOM cost transmission drawer grid.</summary>
    public IReadOnlyList<EveGridColumnSpec> ChainColumns { get; } =
    [
        new("Level", "层级", nameof(ChainRowViewModel.Level), nameof(ChainRowViewModel.LevelValue), 55, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center, IsNumeric: true),
        new("Name", "材料名", nameof(ChainRowViewModel.Name), nameof(ChainRowViewModel.Name), 140, EveColumnWidthMode.Star),
        new("Quantity", "用量", nameof(ChainRowViewModel.Quantity), nameof(ChainRowViewModel.QuantityValue), 70, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("CostShare", "成本占比%", nameof(ChainRowViewModel.CostShare), nameof(ChainRowViewModel.CostShareValue), 78, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Change30", "价格涨跌%", nameof(ChainRowViewModel.Change30), nameof(ChainRowViewModel.Change30Value), 82, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("NotCaughtUp", "未跟涨度", nameof(ChainRowViewModel.NotCaughtUp), nameof(ChainRowViewModel.NotCaughtUpValue), 78, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentOrange", IsNumeric: true),
    ];

    /// <summary>Selects an index card to highlight its curve.</summary>
    [RelayCommand]
    private void SelectIndexCard(string? code)
    {
        if (string.IsNullOrWhiteSpace(code))
        {
            return;
        }

        SelectedIndexCode = code;
        for (var i = 0; i < IndexCards.Count; i++)
        {
            var card = IndexCards[i];
            IndexCards[i] = card with { IsPicked = string.Equals(card.Code, code, StringComparison.Ordinal) };
        }

        IndexChartUpdated?.Invoke();
    }

    /// <summary>Opens the 560px BOM drawer when a mover row is selected.</summary>
    [RelayCommand]
    private void OpenBomForMover(MoverRowViewModel? mover)
    {
        if (mover is null)
        {
            return;
        }

        IsDetailDrawerOpen = true;
    }

    partial void OnShowMovingAverage7Changed(bool value) => IndexChartUpdated?.Invoke();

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

    /// <summary>Watchlist stats bar: best buy price.</summary>
    [ObservableProperty]
    public partial string WatchlistBuyText { get; set; } = "—";

    /// <summary>Watchlist stats bar: best sell price.</summary>
    [ObservableProperty]
    public partial string WatchlistSellText { get; set; } = "—";

    /// <summary>Watchlist stats bar: 30-day high.</summary>
    [ObservableProperty]
    public partial string WatchlistHigh30dText { get; set; } = "—";

    /// <summary>Watchlist stats bar: 30-day low.</summary>
    [ObservableProperty]
    public partial string WatchlistLow30dText { get; set; } = "—";

    /// <summary>Saves high/low alert thresholds for the selected watchlist item.</summary>
    [RelayCommand]
    private void SaveWatchlistAlert()
    {
        if (SelectedWatchlistRow is null)
        {
            Watchlist.StatusText = "请先在左侧选择关注物品。";
            return;
        }

        double? high = null;
        if (!string.IsNullOrWhiteSpace(AlertHighText))
        {
            if (!double.TryParse(AlertHighText.Trim(), NumberStyles.Any, CultureInfo.InvariantCulture, out var h) || h <= 0)
            {
                Watchlist.StatusText = "高价预警请输入大于 0 的数字，或留空清除。";
                return;
            }

            high = h;
        }

        double? low = null;
        if (!string.IsNullOrWhiteSpace(AlertLowText))
        {
            if (!double.TryParse(AlertLowText.Trim(), NumberStyles.Any, CultureInfo.InvariantCulture, out var l) || l <= 0)
            {
                Watchlist.StatusText = "低价预警请输入大于 0 的数字，或留空清除。";
                return;
            }

            low = l;
        }

        var selectedId = SelectedWatchlistRow.Id;
        if (Watchlist.SaveThresholds(SelectedWatchlistRow, low, high))
        {
            SelectedWatchlistRow = Watchlist.Rows.FirstOrDefault(r => r.Id == selectedId);
            WatchlistAlertHigh = high;
            WatchlistAlertLow = low;
            WatchlistChartUpdated?.Invoke();
        }
    }

    /// <summary>Removes the selected item from the watchlist.</summary>
    [RelayCommand]
    private void RemoveSelectedWatchlist()
    {
        if (SelectedWatchlistRow is null)
        {
            Watchlist.StatusText = "请先在左侧选择关注物品。";
            return;
        }

        var target = SelectedWatchlistRow;
        Watchlist.Remove(target);
        SelectedWatchlistRow = Watchlist.Rows.FirstOrDefault();
        OnPropertyChanged(nameof(WatchlistCountText));
    }

    // ── Watchlist Top Add Bar, Sort, Context Menu & Lazy BOM ──
    public ObservableCollection<QuerySuggestItem> WatchlistSuggestions { get; } = [];

    [ObservableProperty]
    public partial string WatchlistSearchText { get; set; } = string.Empty;

    [ObservableProperty]
    public partial bool IsWatchlistSuggestOpen { get; set; }

    [ObservableProperty]
    public partial int PendingWatchlistTypeId { get; set; }

    [ObservableProperty]
    public partial string PendingWatchlistItemName { get; set; } = "未选择物品";

    public IReadOnlyList<string> WatchlistRegions { get; } =
        [.. TradeHubs.All.Select(h => h.FullName)];

    [ObservableProperty]
    public partial int SelectedWatchlistRegionIndex { get; set; }

    public IReadOnlyList<string> WatchlistSortOptions { get; } = ["名称", "差价%", "买价", "卖价", "区域"];

    [ObservableProperty]
    public partial string SelectedWatchlistSort { get; set; } = "名称";

    [ObservableProperty]
    public partial bool IsWatchlistBomExpanded { get; set; }

    public ObservableCollection<WatchlistBomRow> WatchlistBomRows { get; } = [];

    public string WatchlistCountText => $"共 {Watchlist.Rows.Count} 项关注";

    public string DrawerItemName =>
        _itemQuery?.Find((int)Chain.ProductId)?.ZhName
        ?? _itemQuery?.Find((int)Chain.ProductId)?.EnName
        ?? $"#{(int)Chain.ProductId}";

    partial void OnWatchlistSearchTextChanged(string value)
    {
        if (_suppressWatchlistSuggest)
        {
            return;
        }

        WatchlistSuggestions.Clear();
        var kw = value?.Trim() ?? string.Empty;
        if (_itemQuery is null || kw.Length == 0)
        {
            IsWatchlistSuggestOpen = false;
            return;
        }

        try
        {
            foreach (var item in _itemQuery.SearchByName(kw, 12))
            {
                var name = item.ZhName ?? item.EnName;
                if (!string.IsNullOrWhiteSpace(name))
                {
                    WatchlistSuggestions.Add(new QuerySuggestItem(item.TypeId, name, $"#{item.TypeId}"));
                }
            }

            IsWatchlistSuggestOpen = WatchlistSuggestions.Count > 0;
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            WatchlistSuggestions.Clear();
            IsWatchlistSuggestOpen = false;
            Chain.StatusText = $"本地物品库未就绪或查询失败：{ex.Message}";
        }
    }

    [RelayCommand]
    private void SelectWatchlistSuggestion(QuerySuggestItem? item)
    {
        if (item is null)
        {
            return;
        }

        IsWatchlistSuggestOpen = false;
        PendingWatchlistTypeId = item.TypeId;
        PendingWatchlistItemName = item.Name;
        Watchlist.InputTypeId = item.TypeId.ToString(CultureInfo.InvariantCulture);
        _suppressWatchlistSuggest = true;
        try
        {
            WatchlistSearchText = item.Name;
        }
        finally
        {
            _suppressWatchlistSuggest = false;
        }
    }

    [RelayCommand]
    private void AddWatchlistItem()
    {
        if (PendingWatchlistTypeId > 0)
        {
            Watchlist.InputTypeId = PendingWatchlistTypeId.ToString(CultureInfo.InvariantCulture);
        }

        Watchlist.AddCommand.Execute(null);
        SortWatchlistRows();
        OnPropertyChanged(nameof(WatchlistCountText));
    }

    [RelayCommand]
    private void RefreshWatchlistPrices()
    {
        Watchlist.Reload();
        SortWatchlistRows();
        OnPropertyChanged(nameof(WatchlistCountText));
    }

    [RelayCommand]
    private async Task SetWatchlistBuyThresholdAsync(WatchlistRowViewModel? row)
    {
        row ??= SelectedWatchlistRow;
        if (row is null || _dialogs is null)
        {
            return;
        }

        var input = await _dialogs.PromptTextAsync("设置买价阈值", $"物品：{row.ItemName}", row.ThresholdBuy?.ToString("0.##", CultureInfo.InvariantCulture)).ConfigureAwait(true);
        if (input is not null && double.TryParse(input.Trim(), NumberStyles.Any, CultureInfo.InvariantCulture, out var val) && val > 0)
        {
            Watchlist.SaveThresholds(row, val, row.ThresholdSell);
            SortWatchlistRows();
        }
    }

    [RelayCommand]
    private async Task SetWatchlistSellThresholdAsync(WatchlistRowViewModel? row)
    {
        row ??= SelectedWatchlistRow;
        if (row is null || _dialogs is null)
        {
            return;
        }

        var input = await _dialogs.PromptTextAsync("设置卖价阈值", $"物品：{row.ItemName}", row.ThresholdSell?.ToString("0.##", CultureInfo.InvariantCulture)).ConfigureAwait(true);
        if (input is not null && double.TryParse(input.Trim(), NumberStyles.Any, CultureInfo.InvariantCulture, out var val) && val > 0)
        {
            Watchlist.SaveThresholds(row, row.ThresholdBuy, val);
            SortWatchlistRows();
        }
    }

    [RelayCommand]
    private async Task DeleteWatchlistItemAsync(WatchlistRowViewModel? row)
    {
        row ??= SelectedWatchlistRow;
        if (row is null)
        {
            return;
        }

        if (_dialogs is not null && !await _dialogs.ConfirmDeleteAsync("关注物品", row.ItemName).ConfigureAwait(true))
        {
            return;
        }

        Watchlist.Remove(row);
        SelectedWatchlistRow = Watchlist.Rows.FirstOrDefault();
        OnPropertyChanged(nameof(WatchlistCountText));
    }

    partial void OnSelectedWatchlistSortChanged(string value) => SortWatchlistRows();

    private void SortWatchlistRows()
    {
        var sorted = SelectedWatchlistSort switch
        {
            "差价%" => Watchlist.Rows.OrderByDescending(r => r.SpreadPercentValue).ToList(),
            "买价" => Watchlist.Rows.OrderByDescending(r => r.BuyPriceValue).ToList(),
            "卖价" => Watchlist.Rows.OrderByDescending(r => r.SellPriceValue).ToList(),
            "区域" => Watchlist.Rows.OrderBy(r => r.RegionText, StringComparer.Ordinal).ToList(),
            _ => Watchlist.Rows.OrderBy(r => r.ItemName, StringComparer.Ordinal).ToList(),
        };

        Watchlist.Rows.Clear();
        foreach (var r in sorted)
        {
            Watchlist.Rows.Add(r);
        }
    }

    partial void OnIsWatchlistBomExpandedChanged(bool value)
    {
        if (value)
        {
            LoadWatchlistBom();
        }
    }

    private void LoadWatchlistBom()
    {
        WatchlistBomRows.Clear();
        if (_recipes is null || SelectedWatchlistRow is null)
        {
            return;
        }

        var root = BomTree.Expand(
            _recipes,
            SelectedWatchlistRow.TypeId,
            1,
            meLevel: 0,
            resolveName: id => _itemQuery?.Find(id)?.ZhName ?? id.ToString(CultureInfo.InvariantCulture),
            resolveUnitPrice: _ => null);

        foreach (var leaf in BomTree.Leaves(root))
        {
            if (leaf.TypeId == SelectedWatchlistRow.TypeId)
            {
                continue;
            }

            WatchlistBomRows.Add(new WatchlistBomRow(leaf.Name, leaf.Quantity.ToString("N0", CultureInfo.InvariantCulture)));
        }
    }

    [RelayCommand]
    private void AddDrawerItemToPlan()
    {
        if (Chain.ProductId <= 0)
        {
            return;
        }

        if (_planRepo is not null)
        {
            var cmd = new CreatePlanCommand(
                ProductTypeId: (int)Chain.ProductId,
                ProductName: DrawerItemName,
                BlueprintTypeId: null,
                Runs: 1,
                Parallels: 1,
                MeLevel: 0,
                TeLevel: 0,
                MaterialHub: "Jita",
                SellHub: "Jita",
                Facility: "NPC",
                CharacterName: string.Empty,
                Status: "pending",
                Profit: 0,
                Margin: 0,
                Score: 0,
                MaterialCost: 0);
            _planRepo.Create(cmd);
            _changeFeed?.Publish(ChangeTopic.Plans);
            Chain.StatusText = $"已将 {DrawerItemName} 加入制造计划";
        }
        else
        {
            Chain.StatusText = $"制造计划服务未连接：{DrawerItemName}";
        }
    }

    partial void OnSelectedWatchlistRowChanged(WatchlistRowViewModel? value)
    {
        if (value is null)
        {
            AlertHighText = string.Empty;
            AlertLowText = string.Empty;
            WatchlistAlertHigh = null;
            WatchlistAlertLow = null;
            WatchlistHistory90d = [];
            WatchlistBuyText = "—";
            WatchlistSellText = "—";
            WatchlistHigh30dText = "—";
            WatchlistLow30dText = "—";
            WatchlistChartUpdated?.Invoke();
            return;
        }

        AlertHighText = value.ThresholdSell is > 0
            ? value.ThresholdSell.Value.ToString("0.##", CultureInfo.InvariantCulture)
            : string.Empty;
        AlertLowText = value.ThresholdBuy is > 0
            ? value.ThresholdBuy.Value.ToString("0.##", CultureInfo.InvariantCulture)
            : string.Empty;
        WatchlistAlertHigh = value.ThresholdSell is > 0 ? value.ThresholdSell : null;
        WatchlistAlertLow = value.ThresholdBuy is > 0 ? value.ThresholdBuy : null;

        WatchlistBuyText = value.LastBuyPrice is > 0
            ? value.LastBuyPrice.Value.ToString("N2", CultureInfo.InvariantCulture)
            : "—";
        WatchlistSellText = value.LastSellPrice is > 0
            ? value.LastSellPrice.Value.ToString("N2", CultureInfo.InvariantCulture)
            : "—";

        var history = _priceHistory?.ListRecent(value.TypeId, value.RegionId, 90) ?? [];
        WatchlistHistory90d = history;

        var last30 = history.TakeLast(30).Where(p => p.Average is > 0).Select(p => p.Average!.Value).ToArray();
        WatchlistHigh30dText = last30.Length > 0 ? last30.Max().ToString("N2", CultureInfo.InvariantCulture) : "—";
        WatchlistLow30dText = last30.Length > 0 ? last30.Min().ToString("N2", CultureInfo.InvariantCulture) : "—";

        WatchlistChartUpdated?.Invoke();
        if (IsWatchlistBomExpanded)
        {
            LoadWatchlistBom();
        }
    }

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
    /// <param name="daysText">7, 30, 90, or 180.</param>
    [RelayCommand]
    private async Task SetRangeDaysAsync(string? daysText)
    {
        if (!int.TryParse(daysText, NumberStyles.Integer, CultureInfo.InvariantCulture, out var days) || days <= 0)
        {
            return;
        }

        RangeDays = days;
        await RefreshIndicesAsync().ConfigureAwait(true);
    }

    /// <summary>Refreshes the 5 MER indices from local market history.</summary>
    [RelayCommand]
    public async Task RefreshIndicesAsync()
    {
        Pulse.EnsureLoaded();
        RefreshPulseSections();
        if (_indexService is null || IsCalculatingIndices)
        {
            IndexChartUpdated?.Invoke();
            return;
        }

        IsCalculatingIndices = true;
        try
        {
            var snapshot = await _indexService.ComputeSnapshotAsync(10000002).ConfigureAwait(true);
            IndexSeries = snapshot.Indices;
            for (var i = 0; i < IndexCards.Count; i++)
            {
                var card = IndexCards[i];
                var match = snapshot.Indices.FirstOrDefault(s => s.Code == card.Code);
                if (match is not null)
                {
                    IndexCards[i] = card with
                    {
                        ValueText = match.CurrentValue.ToString("N2", CultureInfo.InvariantCulture),
                        ChangeText = match.ChangePct1d.ToString("+0.00;-0.00;0.00", CultureInfo.InvariantCulture) + "%",
                        IsPicked = string.Equals(card.Code, SelectedIndexCode, StringComparison.Ordinal),
                    };
                }
            }

            IndexChartUpdated?.Invoke();
        }
        finally
        {
            IsCalculatingIndices = false;
        }
    }

    private void RefreshPulseSections()
    {
        var movers = Pulse.Movers;
        var up = movers.Count(m => m.ChangeValue > 0);
        var down = movers.Count(m => m.ChangeValue < 0);
        UpCountText = up.ToString(CultureInfo.InvariantCulture);
        DownCountText = down.ToString(CultureInfo.InvariantCulture);

        TopGainers.Clear();
        foreach (var g in movers.Where(m => m.ChangeValue > 0).OrderByDescending(m => m.ChangeValue).Take(15))
        {
            TopGainers.Add(g);
        }

        TopLosers.Clear();
        foreach (var l in movers.Where(m => m.ChangeValue < 0).OrderBy(m => m.ChangeValue).Take(15))
        {
            TopLosers.Add(l);
        }

        BasketMembers.Clear();
        foreach (var m in movers.Take(10))
        {
            double.TryParse(m.PriceText.Replace(",", string.Empty, StringComparison.Ordinal), NumberStyles.Any, CultureInfo.InvariantCulture, out var priceVal);
            BasketMembers.Add(new IndexBasketMemberRow(
                0,
                m.Name,
                m.PriceText,
                priceVal,
                m.ChangeText,
                m.ChangeValue,
                "10.0%",
                10.0));
        }
    }

    partial void OnActiveTabIndexChanged(int value)
    {
        OnPropertyChanged(nameof(IsPulseTab));
        OnPropertyChanged(nameof(IsWatchlistTab));
    }
}
