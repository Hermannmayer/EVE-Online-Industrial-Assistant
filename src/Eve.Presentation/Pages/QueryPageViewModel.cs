using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;
using Eve.Presentation.Items;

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

/// <summary>ViewModel for Page 1: 物品查询 (QueryPage).</summary>
public sealed partial class QueryPageViewModel : ViewModelBase, IDisposable
{
    private const int MaxHistory = 12;
    private readonly IItemQuery? _itemQuery;
    private readonly ILineCapacityQuery? _lineCapacity;
    private readonly List<QuerySuggestItem> _history = [];
    private CancellationTokenSource? _loadCts;

    /// <summary>Creates the query page ViewModel.</summary>
    /// <param name="browser">Underlying item browser ViewModel.</param>
    /// <param name="itemQuery">Optional item query for prefix suggestions.</param>
    /// <param name="lineCapacity">Optional line capacity query for dashboard.</param>
    public QueryPageViewModel(
        ItemBrowserViewModel browser,
        IItemQuery? itemQuery = null,
        ILineCapacityQuery? lineCapacity = null)
    {
        ArgumentNullException.ThrowIfNull(browser);
        Browser = browser;
        _itemQuery = itemQuery;
        _lineCapacity = lineCapacity;
    }

    /// <summary>Underlying item browser ViewModel.</summary>
    public ItemBrowserViewModel Browser { get; }

    /// <summary>Per-character line capacities shown on the dashboard.</summary>
    public ObservableCollection<CharacterLineCapacity> LineCapacities { get; } = [];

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
        SearchKeyword = item.Name;
        RecordHistory(item);

        Browser.Keyword = item.Name;
        Browser.Reload();
        WorkState = QueryWorkState.Detail;
        StatusText = $"正在查看：{item.Name} (#{item.TypeId})";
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
        if (_lineCapacity is null)
        {
            return;
        }

        try
        {
            var rows = await _lineCapacity.GetAllAsync(ct).ConfigureAwait(true);
            LineCapacities.Clear();
            foreach (var row in rows)
            {
                LineCapacities.Add(row);
            }
        }
        catch (OperationCanceledException)
        {
            // Cancelled when navigating away.
        }
        catch (InvalidOperationException ex)
        {
            StatusText = $"产线容量读取失败：{ex.Message}";
        }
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
        catch (InvalidOperationException)
        {
            IsSuggestOpen = false;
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
