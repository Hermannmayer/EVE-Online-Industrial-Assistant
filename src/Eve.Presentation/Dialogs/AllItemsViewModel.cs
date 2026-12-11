using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;
using Eve.Domain.Analytics;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Dialogs;

/// <summary>Category node in <see cref="AllItemsViewModel"/>.</summary>
/// <param name="Name">Display category name.</param>
/// <param name="FilterKeyword">Optional keyword filter for category items.</param>
public sealed class AllItemCategoryNode(string Name, string FilterKeyword = "")
{
    /// <summary>Category display name.</summary>
    public string Name { get; } = Name;

    /// <summary>Keyword filter passed to item query.</summary>
    public string FilterKeyword { get; } = FilterKeyword;

    /// <summary>Child sub-categories.</summary>
    public ObservableCollection<AllItemCategoryNode> Children { get; } = [];
}

/// <summary>Grid row in <see cref="AllItemsViewModel"/>.</summary>
public sealed class AllItemRow(ItemSummary item)
{
    /// <summary>Type ID.</summary>
    public int TypeId { get; } = item.TypeId;

    /// <summary>Display name.</summary>
    public string Name { get; } = string.IsNullOrWhiteSpace(item.ZhName)
        ? (item.EnName ?? $"#{item.TypeId}")
        : item.ZhName;

    /// <summary>English name.</summary>
    public string EnName { get; } = item.EnName ?? "—";

    /// <summary>Group name.</summary>
    public string GroupName { get; } = item.ZhGroupName ?? item.ZhCategoryName ?? "—";

    /// <summary>Volume value for numeric sorting.</summary>
    public double VolumeValue { get; } = item.Volume ?? 0;

    /// <summary>Formatted volume.</summary>
    public string VolumeText { get; } = item.Volume is > 0
        ? item.Volume.Value.ToString("N2", CultureInfo.InvariantCulture) + " m³"
        : "—";
}

/// <summary>ViewModel for <c>AllItemsPane</c> (全物品分类树 + 右侧网格).</summary>
public sealed partial class AllItemsViewModel : ViewModelBase
{
    private readonly IItemQuery? _itemQuery;
    private readonly Action<AllItemRow>? _onItemActivated;

    /// <summary>Optional close callback when hosted in a modal window.</summary>
    public Action<bool?>? RequestClose { get; set; }

    /// <summary>Creates the all-items browser ViewModel.</summary>
    /// <param name="itemQuery">Optional item query service.</param>
    /// <param name="onItemActivated">Callback invoked when an item is double-clicked or confirmed.</param>
    public AllItemsViewModel(IItemQuery? itemQuery = null, Action<AllItemRow>? onItemActivated = null)
    {
        _itemQuery = itemQuery;
        _onItemActivated = onItemActivated;
        Columns =
        [
            new("TypeId", "ID", nameof(AllItemRow.TypeId), nameof(AllItemRow.TypeId), 78, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
            new("Name", "物品名称", nameof(AllItemRow.Name), nameof(AllItemRow.Name), 220, EveColumnWidthMode.Star),
            new("EnName", "英文名", nameof(AllItemRow.EnName), nameof(AllItemRow.EnName), 180, EveColumnWidthMode.Pixel),
            new("Group", "分组", nameof(AllItemRow.GroupName), nameof(AllItemRow.GroupName), 130, EveColumnWidthMode.Pixel),
            new("Volume", "体积", nameof(AllItemRow.VolumeText), nameof(AllItemRow.VolumeValue), 95, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        ];

        BuildCategories();
    }

    /// <summary>Grid columns.</summary>
    public IReadOnlyList<EveGridColumnSpec> Columns { get; }

    /// <summary>Left-side market category tree.</summary>
    public ObservableCollection<AllItemCategoryNode> Categories { get; } = [];

    /// <summary>Filtered items shown in the right grid.</summary>
    public ObservableCollection<AllItemRow> Items { get; } = [];

    /// <summary>Selected category node.</summary>
    [ObservableProperty]
    public partial AllItemCategoryNode? SelectedCategory { get; set; }

    /// <summary>Selected item row.</summary>
    [ObservableProperty]
    public partial AllItemRow? SelectedItem { get; set; }

    /// <summary>Search keyword.</summary>
    [ObservableProperty]
    public partial string SearchKeyword { get; set; } = string.Empty;

    /// <summary>Status text.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = "选择左侧分类或输入关键字检索";

    partial void OnSelectedCategoryChanged(AllItemCategoryNode? value)
    {
        if (value is not null && string.IsNullOrWhiteSpace(SearchKeyword))
        {
            RefreshItems(value.FilterKeyword);
        }
    }

    partial void OnSearchKeywordChanged(string value) => RefreshItems(value);

    /// <summary>Activates the selected item (double-click or confirm).</summary>
    [RelayCommand]
    public void ActivateSelected()
    {
        if (SelectedItem is null)
        {
            return;
        }

        _onItemActivated?.Invoke(SelectedItem);
        RequestClose?.Invoke(true);
    }

    /// <summary>Refreshes items from <see cref="IItemQuery"/>.</summary>
    public void RefreshItems(string? keyword)
    {
        Items.Clear();
        if (_itemQuery is null)
        {
            StatusText = "物品库未连接。";
            return;
        }

        var found = _itemQuery.SearchByName(keyword, 200);
        foreach (var item in found)
        {
            Items.Add(new AllItemRow(item));
        }

        StatusText = $"共找到 {Items.Count} 个物品";
    }

    private void BuildCategories()
    {
        var all = new AllItemCategoryNode("全部物品");
        all.Children.Add(new AllItemCategoryNode("舰船", "护卫舰"));
        all.Children.Add(new AllItemCategoryNode("装备与改装件", "改装件"));
        all.Children.Add(new AllItemCategoryNode("矿物与反应", "矿"));
        all.Children.Add(new AllItemCategoryNode("蓝图与发明", "蓝图"));
        all.Children.Add(new AllItemCategoryNode("技能与增值", "伊甸币"));
        Categories.Add(all);
    }
}

/// <summary>ViewModel for <c>PriceHistoryChartWindow</c> (ScottPlot 30/90/365 天 K 线与均线大图).</summary>
public sealed partial class PriceHistoryChartViewModel : ViewModelBase
{
    private readonly IPriceHistoryQuery? _historyQuery;

    /// <summary>Optional close callback invoked by the host window.</summary>
    public Action<bool?>? RequestClose { get; set; }

    /// <summary>Creates the price history chart ViewModel.</summary>
    public PriceHistoryChartViewModel(
        int typeId = 0,
        string itemName = "市场历史趋势",
        int regionId = 10000002,
        IPriceHistoryQuery? historyQuery = null)
    {
        TypeId = typeId;
        ItemName = itemName;
        RegionId = regionId;
        _historyQuery = historyQuery;
    }

    /// <summary>Item type ID.</summary>
    public int TypeId { get; }

    /// <summary>Item display name.</summary>
    public string ItemName { get; }

    /// <summary>Market region ID.</summary>
    public int RegionId { get; }

    /// <summary>Active day window (30 / 90 / 365).</summary>
    [ObservableProperty]
    public partial int Days { get; set; } = 90;

    /// <summary>Loaded history points.</summary>
    public IReadOnlyList<PriceHistoryPoint> Points { get; private set; } = [];

    /// <summary>Status summary.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪";

    /// <summary>Event raised whenever history points are reloaded so the chart re-renders.</summary>
    public event EventHandler? PointsChanged;

    /// <summary>Selects the 30-day window.</summary>
    [RelayCommand]
    private void SetDays30() => Load(30);

    /// <summary>Selects the 90-day window.</summary>
    [RelayCommand]
    private void SetDays90() => Load(90);

    /// <summary>Selects the 365-day window.</summary>
    [RelayCommand]
    private void SetDays365() => Load(365);

    /// <summary>Loads history points for the requested day count.</summary>
    public void Load(int days = 90)
    {
        Days = days;
        if (_historyQuery is null || TypeId <= 0)
        {
            Points = [];
            StatusText = "暂无历史价格数据";
            PointsChanged?.Invoke(this, EventArgs.Empty);
            return;
        }

        Points = _historyQuery.ListRecent(TypeId, RegionId, days);
        StatusText = Points.Count > 0
            ? $"{ItemName} · 最近 {Points.Count} 个交易日（区间 {days} 天）"
            : "所选区间内无历史成交记录";
        PointsChanged?.Invoke(this, EventArgs.Empty);
    }

    /// <summary>Closes the dialog.</summary>
    [RelayCommand]
    private void Close() => RequestClose?.Invoke(true);
}
