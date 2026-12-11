using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application;
using Eve.Application.Market;
using Eve.Application.Orders;
using Eve.Application.Queries;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Items;
using Eve.Presentation.Services;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Pages;

/// <summary>Three workspace states for <see cref="QueryPageViewModel"/>.</summary>
public enum QueryWorkState
{
    /// <summary>Idle dashboard: character capacity, asset chart, open orders.</summary>
    Dashboard,

    /// <summary>Selected item detail: 4-quadrant inspection view.</summary>
    Detail,

    /// <summary>Embedded all-items category browser.</summary>
    AllItems,
}

/// <summary>Entry shown in the search suggestion / history popup.</summary>
/// <param name="TypeId">Item type ID.</param>
/// <param name="Name">Display name.</param>
/// <param name="Subtitle">Optional group or history tag.</param>
public sealed record QuerySuggestItem(int TypeId, string Name, string Subtitle);

/// <summary>Asset history point for the dashboard chart (5 series).</summary>
public sealed record AssetPointDto(
    DateTime Date,
    double TotalIsk,
    double OrdersIsk = 0,
    double InventoryIsk = 0,
    double LineValueIsk = 0,
    double WalletIsk = 0);

/// <summary>Compact order depth row for the item detail view.</summary>
public sealed record OrderDepthRow(
    string PriceText,
    double PriceValue,
    string VolumeText,
    long VolumeValue,
    string LocationName);

/// <summary>30-day price history point for the item detail chart.</summary>
public sealed record PriceHistoryDto(int Index, double Average, double Volume);
/// <summary>Compact open order row for the dashboard grid.</summary>
public sealed record OpenOrderSummaryRow(
    string ItemName,
    string SideText,
    string PriceText,
    double PriceValue,
    string RemainText,
    long RemainValue,
    string TotalValueText,
    double TotalValue);

/// <summary>ViewModel for Page 1: 物品查询 (QueryPage).</summary>
public sealed partial class QueryPageViewModel : ViewModelBase, IDisposable, Eve.Presentation.Shell.IPageLifecycle
{
    public string? UpdateStatusBar() => "物品查询 · 仪表盘与市场详情";

    public Task OnShownAsync(CancellationToken ct = default) => RefreshDashboardAsync();
    private const int MaxHistory = 12;
    private readonly IItemQuery? _itemQuery;
    private readonly ILineCapacityQuery? _lineCapacity;
    private readonly IAssetSnapshotQuery? _assetSnapshots;
    private readonly IOpenOrderQuery? _openOrders;
    private readonly IPriceHistoryQuery? _priceHistory;
    private readonly IWatchlistRepository? _watchlist;
    private readonly IDialogService? _dialogs;
    private readonly IOrderImportService? _orderImport;
    private readonly IPriceRefreshService? _priceRefresh;
    private readonly IScoringQuery? _scoringQuery;
    private readonly IChangeFeed? _changeFeed;
    private readonly List<QuerySuggestItem> _history = [];
    private CancellationTokenSource? _loadCts;

    /// <summary>Creates the query page ViewModel.</summary>
    public QueryPageViewModel(
        ItemBrowserViewModel browser,
        IItemQuery? itemQuery = null,
        ILineCapacityQuery? lineCapacity = null,
        IAssetSnapshotQuery? assetSnapshots = null,
        IOpenOrderQuery? openOrders = null,
        IPriceHistoryQuery? priceHistory = null,
        IWatchlistRepository? watchlist = null,
        IDialogService? dialogs = null,
        IOrderImportService? orderImport = null,
        IPriceRefreshService? priceRefresh = null,
        IScoringQuery? scoringQuery = null,
        IChangeFeed? changeFeed = null)
    {
        ArgumentNullException.ThrowIfNull(browser);
        Browser = browser;
        _itemQuery = itemQuery;
        _lineCapacity = lineCapacity;
        _assetSnapshots = assetSnapshots;
        _openOrders = openOrders;
        _priceHistory = priceHistory;
        _watchlist = watchlist;
        _dialogs = dialogs;
        _orderImport = orderImport;
        _priceRefresh = priceRefresh;
        _scoringQuery = scoringQuery;
        _changeFeed = changeFeed;

        AllItems = new AllItemsViewModel(
            itemQuery: _itemQuery,
            onItemActivated: row => SelectSuggestCommand.Execute(
                new QuerySuggestItem(row.TypeId, row.Name, row.GroupName)),
            scoringQuery: _scoringQuery,
            dialogs: _dialogs);
    }

    /// <summary>Embedded all-items browser ViewModel.</summary>
    public AllItemsViewModel AllItems { get; }

    /// <summary>Raised after <see cref="AssetHistoryPoints"/> is refreshed.</summary>
    public event Action? AssetChartUpdated;

    /// <summary>Raised after item detail history/orders are refreshed.</summary>
    public event Action? ItemDetailUpdated;

    /// <summary>Raised when the user clicks "历史行情大图".</summary>
    public event Action<int, string, int, IPriceHistoryQuery?>? OpenHistoryChartRequested;

    /// <summary>Raised when the user clicks "复制物品名".</summary>
    public event Action<string>? CopyTextRequested;

    /// <summary>Underlying item browser ViewModel.</summary>
    public ItemBrowserViewModel Browser { get; }

    /// <summary>Underlying item query for embedded all-items browser.</summary>
    public IItemQuery? ItemQuery => _itemQuery;

    /// <summary>Optional scoring query for embedded all-items browser.</summary>
    public IScoringQuery? ScoringQuery => _scoringQuery;

    /// <summary>Optional dialog service for embedded all-items browser.</summary>
    public IDialogService? Dialogs => _dialogs;

    /// <summary>Per-character line capacities shown on the dashboard.</summary>
    public ObservableCollection<CharacterLineCapacity> LineCapacities { get; } = [];

    /// <summary>Asset history points shown on the dashboard chart.</summary>
    public ObservableCollection<AssetPointDto> AssetHistoryPoints { get; } = [];

    private bool _suppressSuggest;
    private IReadOnlyList<AssetSnapshotRow> _allAssetSnapshots = [];

    /// <summary>Total characters count for dashboard capacity summary.</summary>
    [ObservableProperty]
    public partial int TotalCharactersCount { get; set; }

    /// <summary>Total used slots summary text for dashboard capacity column.</summary>
    [ObservableProperty]
    public partial string TotalUsedSlotsText { get; set; } = "0/0 槽位";

    [ObservableProperty]
    public partial bool ShowTotalSeries { get; set; } = true;

    [ObservableProperty]
    public partial bool ShowOrdersSeries { get; set; } = true;

    [ObservableProperty]
    public partial bool ShowInventorySeries { get; set; } = true;

    [ObservableProperty]
    public partial bool ShowLineValueSeries { get; set; } = true;

    [ObservableProperty]
    public partial bool ShowWalletSeries { get; set; } = true;

    [ObservableProperty]
    public partial string AssetTimeRange { get; set; } = "30d";

    [ObservableProperty]
    public partial bool HasAssetSnapshots { get; set; }

    [ObservableProperty]
    public partial string WalletInputText { get; set; } = string.Empty;

    [ObservableProperty]
    public partial bool IncludeCorpWallet { get; set; }

    /// <summary>Sell open orders sorted ascending by price (untruncated).</summary>
    public ObservableCollection<OpenOrderSummaryRow> SellOpenOrders { get; } = [];

    /// <summary>Buy open orders sorted descending by price (untruncated).</summary>
    public ObservableCollection<OpenOrderSummaryRow> BuyOpenOrders { get; } = [];

    /// <summary>Toggles one of the 5 asset chart series; refuses to hide the last visible series.</summary>
    [RelayCommand]
    private void ToggleAssetSeries(string? key)
    {
        var visibleCount = (ShowTotalSeries ? 1 : 0)
            + (ShowOrdersSeries ? 1 : 0)
            + (ShowInventorySeries ? 1 : 0)
            + (ShowLineValueSeries ? 1 : 0)
            + (ShowWalletSeries ? 1 : 0);

        bool CanTurnOff(bool current) => !current || visibleCount > 1;

        switch (key)
        {
            case "total" when CanTurnOff(ShowTotalSeries): ShowTotalSeries = !ShowTotalSeries; break;
            case "orders" when CanTurnOff(ShowOrdersSeries): ShowOrdersSeries = !ShowOrdersSeries; break;
            case "inventory" when CanTurnOff(ShowInventorySeries): ShowInventorySeries = !ShowInventorySeries; break;
            case "line" when CanTurnOff(ShowLineValueSeries): ShowLineValueSeries = !ShowLineValueSeries; break;
            case "wallet" when CanTurnOff(ShowWalletSeries): ShowWalletSeries = !ShowWalletSeries; break;
            default: return;
        }

        AssetChartUpdated?.Invoke();
    }

    /// <summary>Switches the asset chart time window in memory without re-querying DB.</summary>
    [RelayCommand]
    private void SetAssetTimeRange(string? range)
    {
        if (string.IsNullOrWhiteSpace(range))
        {
            return;
        }

        AssetTimeRange = range;
        RebuildAssetSeriesFromCache();
    }

    [RelayCommand]
    private void RecordWalletSnapshot()
    {
        StatusText = string.IsNullOrWhiteSpace(WalletInputText)
            ? "请输入钱包余额后记录"
            : $"已记录钱包余额 {WalletInputText}（含军团={IncludeCorpWallet}）";
    }

    [RelayCommand]
    private async Task ReadOrdersAsync()
    {
        if (_orderImport is null)
        {
            StatusText = "挂单导入服务未就绪";
            return;
        }

        IsLoadingOrders = true;
        try
        {
            var result = await _orderImport.ImportLatestAsync().ConfigureAwait(true);
            StatusText = result.Message;
            if (result.Ok && _dialogs is not null)
            {
                var dlgVm = new OrderChangeViewModel(result.Changes ?? [], result.Imported, WalletInputText);
                var confirmed = await _dialogs.ShowCustomAsync<OrderChangeViewModel, bool?>(dlgVm).ConfigureAwait(true);
                if (confirmed == true && !string.IsNullOrWhiteSpace(dlgVm.WalletText))
                {
                    WalletInputText = dlgVm.WalletText;
                }
            }

            await RefreshDashboardAsync().ConfigureAwait(true);
        }
        catch (Exception ex) when (ex is InvalidOperationException or IOException)
        {
            StatusText = $"读取订单失败：{ex.Message}";
        }
        finally
        {
            IsLoadingOrders = false;
        }
    }

    [RelayCommand]
    private async Task SyncEsiOrdersAsync()
    {
        IsLoadingOrders = true;
        try
        {
            await RefreshDashboardAsync().ConfigureAwait(true);
            StatusText = "已完成角色市场挂单同步";
        }
        finally
        {
            IsLoadingOrders = false;
        }
    }

    [RelayCommand]
    private async Task RefreshOrderMarketAsync()
    {
        if (_priceRefresh is null)
        {
            await RefreshDashboardAsync().ConfigureAwait(true);
            return;
        }

        IsLoadingOrders = true;
        try
        {
            await _priceRefresh.RefreshAsync(GetSelectedRegionId()).ConfigureAwait(true);
            _changeFeed?.Publish(ChangeTopic.Prices);
            await RefreshDashboardAsync().ConfigureAwait(true);
            StatusText = "已刷新挂单关联市场行情";
        }
        catch (Exception ex) when (ex is InvalidOperationException or HttpRequestException or TimeoutException)
        {
            StatusText = $"刷新行情失败：{ex.Message}";
        }
        finally
        {
            IsLoadingOrders = false;
        }
    }

    /// <summary>Parses pasted order text and opens confirmation dialog.</summary>
    public async Task ImportOrdersFromClipboardAsync(string? text)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            StatusText = "剪贴板为空，无法导入挂单";
            return;
        }

        var parsed = Eve.Domain.Orders.OrderExportParser.Parse(text);
        if (parsed.Orders.Count == 0)
        {
            StatusText = "未在剪贴板中识别到有效挂单行";
            return;
        }

        if (_dialogs is not null)
        {
            var dlgVm = new OrderChangeViewModel([], parsed.Orders.Count, WalletInputText);
            await _dialogs.ShowCustomAsync<OrderChangeViewModel, bool?>(dlgVm).ConfigureAwait(true);
        }

        StatusText = $"从剪贴板解析到 {parsed.Orders.Count} 笔挂单（跳过 {parsed.Skipped} 行）";
        await RefreshDashboardAsync().ConfigureAwait(true);
    }

    /// <summary>Available refine character profiles.</summary>
    public ObservableCollection<string> RefineCharacters { get; } = ["默认角色"];

    [ObservableProperty]
    public partial string SelectedRefineCharacter { get; set; } = "默认角色";

    /// <summary>Refine facility choices.</summary>
    public IReadOnlyList<string> RefineFacilities { get; } = ["NPC 空间站 (50%)", "玩家设施 (54%)"];

    [ObservableProperty]
    public partial string SelectedRefineFacility { get; set; } = "NPC 空间站 (50%)";

    [ObservableProperty]
    public partial decimal RefineQuantity { get; set; } = 100m;

    [ObservableProperty]
    public partial decimal CraftQuantity { get; set; } = 1m;

    [ObservableProperty]
    public partial int SelectedMaterialHubIndex { get; set; }

    partial void OnSelectedRefineFacilityChanged(string value)
    {
        Browser.RefineYield = value.Contains("玩家", StringComparison.Ordinal)
            ? 0.54
            : Eve.Domain.Formulas.MarketFormulas.ReprocessingStationBase;
    }

    partial void OnRefineQuantityChanged(decimal value)
    {
        Browser.RefineQuantity = Math.Max(1, (int)Math.Round(value));
    }

    partial void OnCraftQuantityChanged(decimal value)
    {
        Browser.RecipeRuns = Math.Max(1, (int)Math.Round(value));
    }

    partial void OnSelectedMaterialHubIndexChanged(int value)
    {
        Browser.RecipeHubIndex = Math.Max(0, value);
    }

    /// <summary>Open orders shown on the dashboard right pane.</summary>
    public ObservableCollection<OpenOrderSummaryRow> OpenOrders { get; } = [];

    /// <summary>5 columns for the dashboard open-order grid.</summary>
    public IReadOnlyList<EveGridColumnSpec> OpenOrderColumns { get; } =
    [
        new("ItemName", "物品", nameof(OpenOrderSummaryRow.ItemName), nameof(OpenOrderSummaryRow.ItemName), 120, EveColumnWidthMode.Star),
        new("Side", "方向", nameof(OpenOrderSummaryRow.SideText), nameof(OpenOrderSummaryRow.SideText), 52, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Price", "单价", nameof(OpenOrderSummaryRow.PriceText), nameof(OpenOrderSummaryRow.PriceValue), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Remain", "剩余", nameof(OpenOrderSummaryRow.RemainText), nameof(OpenOrderSummaryRow.RemainValue), 70, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("TotalValue", "总值", nameof(OpenOrderSummaryRow.TotalValueText), nameof(OpenOrderSummaryRow.TotalValue), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
    ];

    /// <summary>Total asset KPI text.</summary>
    [ObservableProperty]
    public partial string TotalAssetText { get; set; } = "—";

    /// <summary>Wallet ISK KPI text.</summary>
    [ObservableProperty]
    public partial string WalletIskText { get; set; } = "—";

    /// <summary>Order escrow KPI text.</summary>
    [ObservableProperty]
    public partial string OrderEscrowText { get; set; } = "—";

    /// <summary>Inventory value KPI text.</summary>
    [ObservableProperty]
    public partial string InventoryValueText { get; set; } = "—";

    /// <summary>Selected item subtitle (TypeId, group, volume).</summary>
    [ObservableProperty]
    public partial string SelectedItemSubtitle { get; set; } = string.Empty;

    /// <summary>Whether the BOM tab is active in the bottom-left quadrant.</summary>
    [ObservableProperty]
    public partial bool IsBomTab { get; set; } = true;

    /// <summary>Whether the Refine tab is active in the bottom-left quadrant.</summary>
    public bool IsRefineTab => !IsBomTab;

    /// <summary>30-day price history points for the detail chart.</summary>
    public ObservableCollection<PriceHistoryDto> ItemHistoryPoints { get; } = [];

    /// <summary>Sell-side order depth rows (ascending price).</summary>
    public ObservableCollection<OrderDepthRow> SellDepthOrders { get; } = [];

    /// <summary>Buy-side order depth rows (descending price).</summary>
    public ObservableCollection<OrderDepthRow> BuyDepthOrders { get; } = [];

    /// <summary>Active open orders related to the selected item.</summary>
    public ObservableCollection<OpenOrderSummaryRow> ItemOpenOrders { get; } = [];

    /// <summary>Summary text for the selected item's orders/inventory.</summary>
    [ObservableProperty]
    public partial string ItemSummaryText { get; set; } = string.Empty;

    /// <summary>4 columns for the 5-hub price comparison grid.</summary>
    public IReadOnlyList<EveGridColumnSpec> HubPriceColumns { get; } =
    [
        new("Hub", "贸易中心", nameof(HubPriceRowViewModel.HubName), nameof(HubPriceRowViewModel.HubName), 90, EveColumnWidthMode.Star),
        new("Sell", "卖一", nameof(HubPriceRowViewModel.SellText), nameof(HubPriceRowViewModel.SellValue), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("Buy", "买一", nameof(HubPriceRowViewModel.BuyText), nameof(HubPriceRowViewModel.BuyValue), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentRed", IsNumeric: true),
        new("Reliable", "可信", nameof(HubPriceRowViewModel.ReliableText), nameof(HubPriceRowViewModel.ReliableText), 56, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
    ];

    /// <summary>3 columns for the sell depth grid.</summary>
    public IReadOnlyList<EveGridColumnSpec> SellDepthColumns { get; } =
    [
        new("Price", "卖价", nameof(OrderDepthRow.PriceText), nameof(OrderDepthRow.PriceValue), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("Volume", "数量", nameof(OrderDepthRow.VolumeText), nameof(OrderDepthRow.VolumeValue), 75, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Location", "地点", nameof(OrderDepthRow.LocationName), nameof(OrderDepthRow.LocationName), 120, EveColumnWidthMode.Star),
    ];

    /// <summary>3 columns for the buy depth grid.</summary>
    public IReadOnlyList<EveGridColumnSpec> BuyDepthColumns { get; } =
    [
        new("Price", "买价", nameof(OrderDepthRow.PriceText), nameof(OrderDepthRow.PriceValue), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentRed", IsNumeric: true),
        new("Volume", "数量", nameof(OrderDepthRow.VolumeText), nameof(OrderDepthRow.VolumeValue), 75, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Location", "地点", nameof(OrderDepthRow.LocationName), nameof(OrderDepthRow.LocationName), 120, EveColumnWidthMode.Star),
    ];

    /// <summary>4 columns for the BOM recipe grid.</summary>
    public IReadOnlyList<EveGridColumnSpec> RecipeColumns { get; } =
    [
        new("Name", "材料", nameof(RecipeMaterialRowViewModel.Name), nameof(RecipeMaterialRowViewModel.Name), 120, EveColumnWidthMode.Star),
        new("Quantity", "数量", nameof(RecipeMaterialRowViewModel.QuantityText), nameof(RecipeMaterialRowViewModel.QuantityValue), 70, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("UnitPrice", "单价", nameof(RecipeMaterialRowViewModel.UnitPriceText), nameof(RecipeMaterialRowViewModel.UnitPriceValue), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Subtotal", "估值", nameof(RecipeMaterialRowViewModel.SubtotalText), nameof(RecipeMaterialRowViewModel.SubtotalValue), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
    ];

    /// <summary>4 columns for the refine output grid.</summary>
    public IReadOnlyList<EveGridColumnSpec> RefineColumns { get; } =
    [
        new("Name", "产物", nameof(RefineOutputRowViewModel.Name), nameof(RefineOutputRowViewModel.Name), 120, EveColumnWidthMode.Star),
        new("Quantity", "数量", nameof(RefineOutputRowViewModel.QuantityText), nameof(RefineOutputRowViewModel.QuantityValue), 70, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("UnitPrice", "单价", nameof(RefineOutputRowViewModel.UnitPriceText), nameof(RefineOutputRowViewModel.UnitPriceValue), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Total", "合计", nameof(RefineOutputRowViewModel.TotalText), nameof(RefineOutputRowViewModel.TotalValue), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
    ];

    partial void OnIsBomTabChanged(bool value) => OnPropertyChanged(nameof(IsRefineTab));

    /// <summary>Suggestions / recent history shown in <c>suggestPopup</c>.</summary>
    public ObservableCollection<QuerySuggestItem> SuggestItems { get; } = [];

    /// <summary>Available market regions for live order lookup.</summary>
    public IReadOnlyList<string> Regions { get; } = ["The Forge (吉他)", "Domain (艾玛)", "Sinq Laison (多迪谢)", "Heimatar (伦斯)", "Metropolis (赫克)"];

    /// <summary>Selected market region.</summary>
    [ObservableProperty]
    public partial string SelectedRegion { get; set; } = "The Forge (吉他)";

    /// <summary>Current workspace state.</summary>
    [ObservableProperty]
    public partial QueryWorkState WorkState { get; set; } = QueryWorkState.Dashboard;

    /// <summary>Whether the dashboard state is active.</summary>
    public bool IsDashboard => WorkState == QueryWorkState.Dashboard;

    /// <summary>Whether the item detail state is active.</summary>
    public bool IsDetail => WorkState == QueryWorkState.Detail;

    /// <summary>Whether the all-items browser state is active.</summary>
    public bool IsAllItems => WorkState == QueryWorkState.AllItems;

    /// <summary>Label for the All-Items / Back toggle button.</summary>
    public string AllItemsButtonText => IsAllItems ? "返回" : "全物品";

    /// <summary>Current search box text.</summary>
    [ObservableProperty]
    public partial string SearchKeyword { get; set; } = string.Empty;

    /// <summary>Whether the suggestion popup is open.</summary>
    [ObservableProperty]
    public partial bool IsSuggestOpen { get; set; }

    /// <summary>Selected item type ID (0 when none).</summary>
    [ObservableProperty]
    public partial int SelectedTypeId { get; set; }

    /// <summary>Selected item display name.</summary>
    [ObservableProperty]
    public partial string SelectedItemName { get; set; } = string.Empty;

    /// <summary>Whether background order refresh is running.</summary>
    [ObservableProperty]
    public partial bool IsLoadingOrders { get; set; }

    /// <summary>Status text shown below toolbar.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪 · 点击搜索框查看历史或输入物品名";

    partial void OnWorkStateChanged(QueryWorkState value)
    {
        OnPropertyChanged(nameof(IsDashboard));
        OnPropertyChanged(nameof(IsDetail));
        OnPropertyChanged(nameof(IsAllItems));
        OnPropertyChanged(nameof(AllItemsButtonText));
    }

    partial void OnSearchKeywordChanged(string value)
    {
        if (_suppressSuggest)
        {
            return;
        }

        RefreshSuggestions(value);
    }

    /// <summary>Toggles between AllItems and Dashboard/Detail.</summary>
    [RelayCommand]
    private void ToggleAllItems()
    {
        IsSuggestOpen = false;
        WorkState = IsAllItems
            ? (SelectedTypeId > 0 ? QueryWorkState.Detail : QueryWorkState.Dashboard)
            : QueryWorkState.AllItems;
    }

    /// <summary>Clears search text and returns to Dashboard.</summary>
    [RelayCommand]
    private void ClearSearch()
    {
        SearchKeyword = string.Empty;
        SelectedTypeId = 0;
        SelectedItemName = string.Empty;
        IsSuggestOpen = false;
        WorkState = QueryWorkState.Dashboard;
        StatusText = "已清空搜索，返回仪表盘";
    }

    /// <summary>Opens suggestion popup with history when search box receives focus.</summary>
    public void OpenSuggestionsOnFocus()
    {
        RefreshSuggestions(SearchKeyword);
        if (SuggestItems.Count > 0)
        {
            IsSuggestOpen = true;
        }
    }

    /// <summary>Selects a suggested item and switches to Detail view.</summary>
    /// <param name="item">Chosen suggestion entry.</param>
    [RelayCommand]
    private void SelectSuggest(QuerySuggestItem? item)
    {
        if (item is null)
        {
            return;
        }

        IsSuggestOpen = false;
        SelectedTypeId = item.TypeId;
        SelectedItemName = item.Name;
        _suppressSuggest = true;
        try
        {
            SearchKeyword = item.Name;
        }
        finally
        {
            _suppressSuggest = false;
        }
        RecordHistory(item);

        Browser.Keyword = item.Name;
        Browser.Reload();
        var matched = Browser.Results.FirstOrDefault(r => r.TypeId == item.TypeId) ?? Browser.Results.FirstOrDefault();
        Browser.SelectedItem = matched;
        SelectedItemSubtitle = matched is not null
            ? $"ID: {item.TypeId} · {matched.GroupName} · {matched.VolumeText}"
            : $"Type ID: {item.TypeId}";

        LoadItemDetail(item.TypeId);
        WorkState = QueryWorkState.Detail;
        StatusText = $"正在查看：{item.Name} (#{item.TypeId})";
    }

    [RelayCommand]
    private void ShowBomTab() => IsBomTab = true;

    [RelayCommand]
    private void ShowRefineTab() => IsBomTab = false;

    [RelayCommand]
    private async Task CreatePlanForItemAsync()
    {
        if (SelectedTypeId <= 0)
        {
            return;
        }

        if (_dialogs is null)
        {
            StatusText = $"已准备为 {SelectedItemName} (#{SelectedTypeId}) 新建生产计划（请前往工业制造页确认）";
            return;
        }

        var result = await _dialogs.ShowFormAsync(
            $"新建生产计划 - {SelectedItemName}",
            [
                new FormFieldSpec("Runs", "流程数 (Runs)", FormFieldKind.Integer, "1"),
                new FormFieldSpec("Notes", "备注", FormFieldKind.Text, SelectedItemName),
            ],
            "创建").ConfigureAwait(true);

        if (result is not null)
        {
            StatusText = $"已提交 {SelectedItemName} 生产计划请求（流程：{result.GetValueOrDefault("Runs", "1")}）";
        }
    }

    [RelayCommand]
    private void AddToWatchlist()
    {
        if (SelectedTypeId <= 0)
        {
            return;
        }

        if (_watchlist is null)
        {
            StatusText = $"关注列表服务未连接：{SelectedItemName}";
            return;
        }

        var id = _watchlist.Add(SelectedTypeId, GetSelectedRegionId(), null);
        StatusText = id is not null
            ? $"已将 {SelectedItemName} 加入关注列表 (#{id})"
            : $"{SelectedItemName} 已在关注列表中或加入失败";
    }

    [RelayCommand]
    private void OpenHistoryChart()
    {
        if (SelectedTypeId <= 0)
        {
            return;
        }

        OpenHistoryChartRequested?.Invoke(SelectedTypeId, SelectedItemName, GetSelectedRegionId(), _priceHistory);
    }

    [RelayCommand]
    private void CopyItemName()
    {
        if (string.IsNullOrWhiteSpace(SelectedItemName))
        {
            return;
        }

        CopyTextRequested?.Invoke(SelectedItemName);
        StatusText = $"已复制物品名：{SelectedItemName}";
    }

    private int GetSelectedRegionId()
    {
        var idx = 0;
        for (var i = 0; i < Regions.Count; i++)
        {
            if (string.Equals(Regions[i], SelectedRegion, StringComparison.Ordinal))
            {
                idx = i;
                break;
            }
        }

        return idx >= 0 && idx < Eve.Domain.Market.TradeHubs.All.Count
            ? Eve.Domain.Market.TradeHubs.All[idx].RegionId
            : 10000002;
    }

    private void LoadItemDetail(int typeId)
    {
        ItemHistoryPoints.Clear();
        if (_priceHistory is not null && typeId > 0)
        {
            try
            {
                var idx = 0;
                foreach (var pt in _priceHistory.ListRecent(typeId, GetSelectedRegionId(), 30))
                {
                    ItemHistoryPoints.Add(new PriceHistoryDto(idx++, pt.Average ?? 0, pt.Volume));
                }
            }
            catch (InvalidOperationException)
            {
                // History optional.
            }
        }

        SellDepthOrders.Clear();
        BuyDepthOrders.Clear();
        ItemOpenOrders.Clear();

        if (_openOrders is not null && typeId > 0)
        {
            try
            {
                var matching = _openOrders.ListAll().Where(o => o.TypeId == typeId).ToList();
                foreach (var o in matching.Where(o => !o.IsBuy).OrderBy(o => o.Price))
                {
                    SellDepthOrders.Add(new OrderDepthRow(
                        o.Price.ToString("N2", CultureInfo.InvariantCulture),
                        o.Price,
                        o.VolumeRemain.ToString("N0", CultureInfo.InvariantCulture),
                        o.VolumeRemain,
                        o.LocationName ?? "—"));
                }

                foreach (var o in matching.Where(o => o.IsBuy).OrderByDescending(o => o.Price))
                {
                    BuyDepthOrders.Add(new OrderDepthRow(
                        o.Price.ToString("N2", CultureInfo.InvariantCulture),
                        o.Price,
                        o.VolumeRemain.ToString("N0", CultureInfo.InvariantCulture),
                        o.VolumeRemain,
                        o.LocationName ?? "—"));
                }

                foreach (var o in matching)
                {
                    ItemOpenOrders.Add(new OpenOrderSummaryRow(
                        o.TypeName ?? $"#{o.TypeId}",
                        o.IsBuy ? "买" : "卖",
                        o.Price.ToString("N2", CultureInfo.InvariantCulture),
                        o.Price,
                        o.VolumeRemain.ToString("N0", CultureInfo.InvariantCulture),
                        o.VolumeRemain,
                        FormatCompactIsk(o.RemainingValue),
                        o.RemainingValue));
                }

                ItemSummaryText = matching.Count > 0
                    ? $"当前角色该物品活跃挂单 {matching.Count} 笔（卖 {SellDepthOrders.Count} / 买 {BuyDepthOrders.Count}）"
                    : "当前角色暂无该物品的活跃市场挂单";
            }
            catch (InvalidOperationException)
            {
                ItemSummaryText = "挂单明细暂不可用";
            }
        }
        else
        {
            ItemSummaryText = "当前角色暂无该物品的活跃市场挂单";
        }

        ItemDetailUpdated?.Invoke();
    }

    /// <summary>Selects the first available suggestion (e.g. on Enter key).</summary>
    public void SelectFirstSuggestion()
    {
        if (SuggestItems.Count > 0)
        {
            SelectSuggest(SuggestItems[0]);
        }
    }

    /// <summary>Loads dashboard data on first display or periodic 60s poll.</summary>
    [RelayCommand]
    public async Task RefreshDashboardAsync()
    {
        _loadCts?.Cancel();
        _loadCts?.Dispose();
        _loadCts = new CancellationTokenSource();
        var ct = _loadCts.Token;

        Browser.ReloadCapacities();

        try
        {
            var capTask = _lineCapacity is not null
                ? _lineCapacity.GetAllAsync(ct)
                : Task.FromResult<IReadOnlyList<CharacterLineCapacity>>([]);
            var assetTask = _assetSnapshots is not null
                ? Task.Run(() => _assetSnapshots.ListRecent(3650), ct)
                : Task.FromResult<IReadOnlyList<AssetSnapshotRow>>([]);
            var orderTask = _openOrders is not null
                ? Task.Run(() => _openOrders.ListAll(), ct)
                : Task.FromResult<IReadOnlyList<OpenOrderRow>>([]);

            await Task.WhenAll(capTask, assetTask, orderTask).ConfigureAwait(true);

            LineCapacities.Clear();
            var usedTotal = 0;
            var maxTotal = 0;
            foreach (var row in capTask.Result)
            {
                LineCapacities.Add(row);
                usedTotal += row.ManufacturingUsed + row.ScienceUsed + row.ReactionUsed;
                maxTotal += row.ManufacturingMax + row.ScienceMax + row.ReactionMax;
            }

            TotalCharactersCount = LineCapacities.Count;
            TotalUsedSlotsText = $"{usedTotal}/{maxTotal} 槽位";

            foreach (var cap in LineCapacities)
            {
                if (!RefineCharacters.Contains(cap.CharacterName))
                {
                    RefineCharacters.Add(cap.CharacterName);
                }
            }

            _allAssetSnapshots = assetTask.Result;
            if (_allAssetSnapshots.Count > 0)
            {
                var latest = _allAssetSnapshots[0];
                TotalAssetText = FormatCompactIsk(latest.Total);
                WalletIskText = FormatCompactIsk(latest.Wallet);
                OrderEscrowText = FormatCompactIsk(latest.Orders);
                InventoryValueText = FormatCompactIsk(latest.Inventory);
            }
            else
            {
                TotalAssetText = "—";
                WalletIskText = "—";
                OrderEscrowText = "—";
                InventoryValueText = "—";
            }

            RebuildAssetSeriesFromCache();

            OpenOrders.Clear();
            SellOpenOrders.Clear();
            BuyOpenOrders.Clear();

            var allOrders = orderTask.Result.Select(o => new OpenOrderSummaryRow(
                o.TypeName ?? $"#{o.TypeId}",
                o.IsBuy ? "买" : "卖",
                o.Price.ToString("N2", CultureInfo.InvariantCulture),
                o.Price,
                o.VolumeRemain.ToString("N0", CultureInfo.InvariantCulture),
                o.VolumeRemain,
                FormatCompactIsk(o.RemainingValue),
                o.RemainingValue)).ToList();

            foreach (var row in allOrders)
            {
                OpenOrders.Add(row);
            }

            foreach (var row in allOrders.Where(r => r.SideText == "卖").OrderBy(r => r.PriceValue))
            {
                SellOpenOrders.Add(row);
            }

            foreach (var row in allOrders.Where(r => r.SideText == "买").OrderByDescending(r => r.PriceValue))
            {
                BuyOpenOrders.Add(row);
            }
        }
        catch (OperationCanceledException)
        {
            // Cancelled when navigating away.
        }
        catch (InvalidOperationException ex)
        {
            StatusText = $"仪表盘读取失败：{ex.Message}";
        }
    }

    private void RebuildAssetSeriesFromCache()
    {
        AssetHistoryPoints.Clear();
        if (_allAssetSnapshots.Count == 0)
        {
            HasAssetSnapshots = false;
            AssetChartUpdated?.Invoke();
            return;
        }

        DateTime? cutoff = AssetTimeRange switch
        {
            "7d" => DateTime.Today.AddDays(-7),
            "30d" => DateTime.Today.AddDays(-30),
            "180d" => DateTime.Today.AddDays(-180),
            _ => null,
        };

        foreach (var snap in _allAssetSnapshots.Reverse())
        {
            if (!DateTime.TryParse(snap.Date, CultureInfo.InvariantCulture, DateTimeStyles.None, out var dt))
            {
                continue;
            }

            if (cutoff.HasValue && dt < cutoff.Value)
            {
                continue;
            }

            AssetHistoryPoints.Add(new AssetPointDto(
                dt,
                snap.Total,
                snap.Orders,
                snap.Inventory,
                snap.LineValue,
                snap.Wallet));
        }

        HasAssetSnapshots = AssetHistoryPoints.Count > 0;
        AssetChartUpdated?.Invoke();
    }

    private static string FormatCompactIsk(double value)
    {
        if (Math.Abs(value) >= 1_000_000_000)
        {
            return (value / 1_000_000_000.0).ToString("N2", CultureInfo.InvariantCulture) + "B";
        }

        if (Math.Abs(value) >= 1_000_000)
        {
            return (value / 1_000_000.0).ToString("N2", CultureInfo.InvariantCulture) + "M";
        }

        if (Math.Abs(value) >= 1_000)
        {
            return (value / 1_000.0).ToString("N1", CultureInfo.InvariantCulture) + "K";
        }

        return value.ToString("N0", CultureInfo.InvariantCulture);
    }

    /// <summary>Cancels any in-flight queries and timers when page is hidden/unloaded.</summary>
    public void Shutdown()
    {
        _loadCts?.Cancel();
        _loadCts?.Dispose();
        _loadCts = null;
    }

    /// <inheritdoc />
    public void Dispose() => Shutdown();

    private void RefreshSuggestions(string? rawKeyword)
    {
        SuggestItems.Clear();
        var keyword = rawKeyword?.Trim() ?? string.Empty;

        if (keyword.Length == 0)
        {
            foreach (var h in _history)
            {
                SuggestItems.Add(h);
            }

            return;
        }

        if (_itemQuery is null)
        {
            return;
        }

        try
        {
            foreach (var item in _itemQuery.SearchByName(keyword, 15))
            {
                var name = item.ZhName ?? item.EnName;
                if (!string.IsNullOrWhiteSpace(name))
                {
                    SuggestItems.Add(new QuerySuggestItem(item.TypeId, name, $"#{item.TypeId}"));
                }
            }

            IsSuggestOpen = SuggestItems.Count > 0;
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            SuggestItems.Clear();
            IsSuggestOpen = false;
            StatusText = $"本地物品库未就绪或查询失败：{ex.Message}";
        }
    }

    private void RecordHistory(QuerySuggestItem item)
    {
        _history.RemoveAll(x => x.TypeId == item.TypeId);
        _history.Insert(0, item with { Subtitle = "最近搜索" });
        if (_history.Count > MaxHistory)
        {
            _history.RemoveRange(MaxHistory, _history.Count - MaxHistory);
        }
    }
}
