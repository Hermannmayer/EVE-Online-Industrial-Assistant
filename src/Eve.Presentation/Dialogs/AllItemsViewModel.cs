using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;
using Eve.Domain.Analytics;
using Eve.Presentation.Services;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Dialogs;

/// <summary>Display mode for <see cref="AllItemsViewModel"/>.</summary>
public enum AllItemsMode
{
    /// <summary>Basic item catalog columns.</summary>
    Basic,

    /// <summary>Manufacturing profitability scoring columns.</summary>
    ManufacturingScore,

    /// <summary>Trade spread/margin scoring columns.</summary>
    TradeScore,
}

/// <summary>Category node in <see cref="AllItemsViewModel"/>.</summary>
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
public sealed class AllItemRow
{
    /// <summary>Creates a basic item row.</summary>
    public AllItemRow(ItemSummary item)
    {
        ArgumentNullException.ThrowIfNull(item);
        TypeId = item.TypeId;
        Name = string.IsNullOrWhiteSpace(item.ZhName)
            ? (item.EnName ?? $"#{item.TypeId}")
            : item.ZhName;
        EnName = item.EnName ?? "—";
        GroupName = item.ZhGroupName ?? item.ZhCategoryName ?? "—";
        VolumeValue = item.Volume ?? 0;
        VolumeText = item.Volume is > 0
            ? item.Volume.Value.ToString("N2", CultureInfo.InvariantCulture) + " m³"
            : "—";
        ScoreText = "—";
        ProfitPerRunText = "—";
        MarginText = "—";
        IskPerHourText = "—";
        CostPerUnitText = "—";
        VerdictText = "—";
    }

    /// <summary>Creates a scored item row.</summary>
    public AllItemRow(ScoredItemRow scored, ItemSummary? summary = null)
    {
        ArgumentNullException.ThrowIfNull(scored);
        TypeId = scored.TypeId;
        Name = scored.Name;
        EnName = summary?.EnName ?? "—";
        GroupName = summary?.ZhGroupName ?? summary?.ZhCategoryName ?? "制造品";
        VolumeValue = summary?.Volume ?? 0;
        VolumeText = summary?.Volume is > 0
            ? summary.Volume.Value.ToString("N2", CultureInfo.InvariantCulture) + " m³"
            : "—";
        ScoreValue = scored.Score;
        ScoreText = scored.Score.ToString("N1", CultureInfo.InvariantCulture);
        ProfitPerRunValue = scored.ProfitPerRun;
        ProfitPerRunText = scored.ProfitPerRun.ToString("N0", CultureInfo.InvariantCulture);
        MarginValue = scored.MarginPercent;
        MarginText = scored.MarginPercent.ToString("N1", CultureInfo.InvariantCulture) + "%";
        IskPerHourValue = scored.IskPerHour;
        IskPerHourText = scored.IskPerHour.ToString("N0", CultureInfo.InvariantCulture);
        CostPerUnitValue = scored.CostPerUnit;
        CostPerUnitText = scored.CostPerUnit.ToString("N2", CultureInfo.InvariantCulture);
        VerdictText = scored.Status;
    }

    public int TypeId { get; }
    public string Name { get; }
    public string EnName { get; }
    public string GroupName { get; }
    public double VolumeValue { get; }
    public string VolumeText { get; }
    public double ScoreValue { get; }
    public string ScoreText { get; }
    public double ProfitPerRunValue { get; }
    public string ProfitPerRunText { get; }
    public double MarginValue { get; }
    public string MarginText { get; }
    public double IskPerHourValue { get; }
    public string IskPerHourText { get; }
    public double CostPerUnitValue { get; }
    public string CostPerUnitText { get; }
    public string VerdictText { get; }
}

/// <summary>ViewModel for <c>AllItemsPane</c> (全物品分类树 + 3 模式评分 + 参数 + 批量对比).</summary>
public sealed partial class AllItemsViewModel : ViewModelBase
{
    private readonly IItemQuery? _itemQuery;
    private readonly IScoringQuery? _scoringQuery;
    private readonly IDialogService? _dialogs;
    private readonly Action<AllItemRow>? _onItemActivated;
    private ScoringParams _scoringParams = new();

    /// <summary>Optional close callback when hosted in a modal window.</summary>
    public Action<bool?>? RequestClose { get; set; }

    /// <summary>Creates the all-items browser ViewModel.</summary>
    public AllItemsViewModel(
        IItemQuery? itemQuery = null,
        Action<AllItemRow>? onItemActivated = null,
        IScoringQuery? scoringQuery = null,
        IDialogService? dialogs = null)
    {
        _itemQuery = itemQuery;
        _onItemActivated = onItemActivated;
        _scoringQuery = scoringQuery;
        _dialogs = dialogs;

        Columns = BuildBasicColumns();
        BuildCategories();
    }

    /// <summary>7-item category filter dropdown options.</summary>
    public IReadOnlyList<string> CategoryFilters { get; } =
        ["全部", "不可制造", "T1制造", "T2发明", "势力", "反应", "行星"];

    /// <summary>Selected category filter.</summary>
    [ObservableProperty]
    public partial string SelectedCategoryFilter { get; set; } = "全部";

    /// <summary>Active table display mode.</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsBasicMode))]
    [NotifyPropertyChangedFor(nameof(IsManufacturingScoreMode))]
    [NotifyPropertyChangedFor(nameof(IsTradeScoreMode))]
    public partial AllItemsMode Mode { get; set; } = AllItemsMode.Basic;

    public bool IsBasicMode => Mode == AllItemsMode.Basic;
    public bool IsManufacturingScoreMode => Mode == AllItemsMode.ManufacturingScore;
    public bool IsTradeScoreMode => Mode == AllItemsMode.TradeScore;

    /// <summary>Grid columns (dynamically replaced when Mode switches).</summary>
    [ObservableProperty]
    public partial IReadOnlyList<EveGridColumnSpec> Columns { get; set; }

    /// <summary>Left-side market category tree.</summary>
    public ObservableCollection<AllItemCategoryNode> Categories { get; } = [];

    /// <summary>Filtered items shown in the right grid.</summary>
    public ObservableCollection<AllItemRow> Items { get; } = [];

    /// <summary>Multi-selected rows bound from <c>EveDataGrid.SelectedItems</c>.</summary>
    public ObservableCollection<object> SelectedItems { get; } = [];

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
            RefreshCurrentView(value.FilterKeyword);
        }
    }

    partial void OnSearchKeywordChanged(string value) => RefreshCurrentView(value);

    partial void OnSelectedCategoryFilterChanged(string value) => RefreshCurrentView(SearchKeyword);

    partial void OnModeChanged(AllItemsMode value)
    {
        Columns = value switch
        {
            AllItemsMode.ManufacturingScore => BuildManufacturingColumns(),
            AllItemsMode.TradeScore => BuildTradeColumns(),
            _ => BuildBasicColumns(),
        };
        RefreshCurrentView(SearchKeyword);
    }

    [RelayCommand]
    private void SetBasicMode() => Mode = AllItemsMode.Basic;

    [RelayCommand]
    private void SetManufacturingMode() => Mode = AllItemsMode.ManufacturingScore;

    [RelayCommand]
    private void SetTradeMode() => Mode = AllItemsMode.TradeScore;

    [RelayCommand]
    private async Task OpenScoreParamsAsync()
    {
        if (_dialogs is null)
        {
            StatusText = "当前上下文不支持弹窗修改评分参数";
            return;
        }

        var modeLabel = Mode == AllItemsMode.TradeScore ? "贸易评分" : "制造评分";
        var vm = new ScoreParamsViewModel(_scoringParams, modeLabel);
        var ok = await _dialogs.ShowCustomAsync<ScoreParamsViewModel, bool?>(vm).ConfigureAwait(true);
        if (ok == true)
        {
            _scoringParams = vm.BuildParams();
            if (Mode == AllItemsMode.Basic)
            {
                Mode = AllItemsMode.ManufacturingScore;
            }
            else
            {
                RefreshCurrentView(SearchKeyword);
            }
        }
    }

    [RelayCommand]
    private async Task OpenCompareAsync()
    {
        if (_dialogs is null)
        {
            return;
        }

        var selected = SelectedItems.OfType<AllItemRow>().ToList();
        if (selected.Count == 0 && SelectedItem is not null)
        {
            selected.Add(SelectedItem);
        }

        if (selected.Count == 0)
        {
            StatusText = "请先选中至少 1 行物品再进行批量对比";
            return;
        }

        var vm = new CompareViewModel(selected);
        await _dialogs.ShowCustomAsync<CompareViewModel, bool?>(vm).ConfigureAwait(true);
    }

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
    public void RefreshItems(string? keyword) => RefreshCurrentView(keyword);

    private void RefreshCurrentView(string? keyword)
    {
        Items.Clear();

        if (Mode != AllItemsMode.Basic && _scoringQuery is not null)
        {
            try
            {
                var scored = _scoringQuery.Scan(_scoringParams);
                var kw = keyword?.Trim();
                foreach (var s in scored)
                {
                    if (!string.IsNullOrEmpty(kw)
                        && !s.Name.Contains(kw, StringComparison.OrdinalIgnoreCase)
                        && !s.TypeId.ToString(CultureInfo.InvariantCulture).Contains(kw, StringComparison.Ordinal))
                    {
                        continue;
                    }

                    var summary = _itemQuery?.Find(s.TypeId);
                    if (!MatchesCategoryFilter(summary, SelectedCategoryFilter))
                    {
                        continue;
                    }

                    Items.Add(new AllItemRow(s, summary));
                }

                StatusText = $"评分模式：共 {Items.Count} 项（ME={_scoringParams.MeLevel}）";
                return;
            }
            catch (Exception ex) when (ex is not OutOfMemoryException)
            {
                Items.Clear();
                StatusText = $"评分查询失败：{ex.Message}";
                return;
            }
        }

        if (_itemQuery is null)
        {
            StatusText = "物品库未连接。";
            return;
        }

        var effectiveKeyword = string.IsNullOrWhiteSpace(keyword) && SelectedCategoryFilter != "全部"
            ? SelectedCategoryFilter switch
            {
                "T1制造" => "护卫舰",
                "T2发明" => "II",
                "势力" => "势力",
                "反应" => "反应",
                "行星" => "行星",
                _ => keyword,
            }
            : keyword;

        try
        {
            var found = _itemQuery.SearchByName(effectiveKeyword, 200);
            foreach (var item in found)
            {
                if (MatchesCategoryFilter(item, SelectedCategoryFilter))
                {
                    Items.Add(new AllItemRow(item));
                }
            }
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            Items.Clear();
            StatusText = $"本地物品库未就绪或查询失败：{ex.Message}";
            return;
        }

        StatusText = $"共找到 {Items.Count} 个物品";
    }

    private static bool MatchesCategoryFilter(ItemSummary? item, string filter)
    {
        if (filter == "全部" || item is null)
        {
            return true;
        }

        var group = item.ZhGroupName ?? string.Empty;
        var cat = item.ZhCategoryName ?? string.Empty;
        var name = item.ZhName ?? item.EnName ?? string.Empty;

        return filter switch
        {
            "不可制造" => cat.Contains('矿', StringComparison.Ordinal) || cat.Contains("技能", StringComparison.Ordinal),
            "T1制造" => !name.Contains("II", StringComparison.Ordinal) && !cat.Contains("行星", StringComparison.Ordinal),
            "T2发明" => name.Contains("II", StringComparison.Ordinal) || group.Contains("T2", StringComparison.OrdinalIgnoreCase),
            "势力" => name.Contains("势力", StringComparison.Ordinal) || group.Contains("势力", StringComparison.Ordinal) || name.Contains("Navy", StringComparison.OrdinalIgnoreCase),
            "反应" => cat.Contains("反应", StringComparison.Ordinal) || group.Contains("反应", StringComparison.Ordinal),
            "行星" => cat.Contains("行星", StringComparison.Ordinal) || group.Contains("行星", StringComparison.Ordinal),
            _ => true,
        };
    }

    private static IReadOnlyList<EveGridColumnSpec> BuildBasicColumns() =>
    [
        new("TypeId", "ID", nameof(AllItemRow.TypeId), nameof(AllItemRow.TypeId), 78, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Name", "物品名称", nameof(AllItemRow.Name), nameof(AllItemRow.Name), 220, EveColumnWidthMode.Star),
        new("EnName", "英文名", nameof(AllItemRow.EnName), nameof(AllItemRow.EnName), 180, EveColumnWidthMode.Pixel),
        new("Group", "分组", nameof(AllItemRow.GroupName), nameof(AllItemRow.GroupName), 130, EveColumnWidthMode.Pixel),
        new("Volume", "体积", nameof(AllItemRow.VolumeText), nameof(AllItemRow.VolumeValue), 95, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
    ];

    private static IReadOnlyList<EveGridColumnSpec> BuildManufacturingColumns() =>
    [
        new("TypeId", "ID", nameof(AllItemRow.TypeId), nameof(AllItemRow.TypeId), 72, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Name", "物品名称", nameof(AllItemRow.Name), nameof(AllItemRow.Name), 180, EveColumnWidthMode.Star),
        new("Score", "制造评分", nameof(AllItemRow.ScoreText), nameof(AllItemRow.ScoreValue), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EvePrimary", IsNumeric: true),
        new("ProfitPerRun", "单轮利润", nameof(AllItemRow.ProfitPerRunText), nameof(AllItemRow.ProfitPerRunValue), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("Margin", "毛利率", nameof(AllItemRow.MarginText), nameof(AllItemRow.MarginValue), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("IskPerHour", "ISK/h", nameof(AllItemRow.IskPerHourText), nameof(AllItemRow.IskPerHourValue), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("CostPerUnit", "单件成本", nameof(AllItemRow.CostPerUnitText), nameof(AllItemRow.CostPerUnitValue), 95, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Verdict", "结论", nameof(AllItemRow.VerdictText), nameof(AllItemRow.VerdictText), 72, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
    ];

    private static IReadOnlyList<EveGridColumnSpec> BuildTradeColumns() =>
    [
        new("TypeId", "ID", nameof(AllItemRow.TypeId), nameof(AllItemRow.TypeId), 72, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Name", "物品名称", nameof(AllItemRow.Name), nameof(AllItemRow.Name), 180, EveColumnWidthMode.Star),
        new("Group", "分组", nameof(AllItemRow.GroupName), nameof(AllItemRow.GroupName), 115, EveColumnWidthMode.Pixel),
        new("Score", "贸易评分", nameof(AllItemRow.ScoreText), nameof(AllItemRow.ScoreValue), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EvePrimary", IsNumeric: true),
        new("Margin", "价差率", nameof(AllItemRow.MarginText), nameof(AllItemRow.MarginValue), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("ProfitPerRun", "单位净利", nameof(AllItemRow.ProfitPerRunText), nameof(AllItemRow.ProfitPerRunValue), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Volume", "体积", nameof(AllItemRow.VolumeText), nameof(AllItemRow.VolumeValue), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
    ];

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

    public int TypeId { get; }
    public string ItemName { get; }
    public int RegionId { get; }

    [ObservableProperty]
    public partial int Days { get; set; } = 90;

    public IReadOnlyList<PriceHistoryPoint> Points { get; private set; } = [];

    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪";

    public event EventHandler? PointsChanged;

    [RelayCommand]
    private void SetDays30() => Load(30);

    [RelayCommand]
    private void SetDays90() => Load(90);

    [RelayCommand]
    private void SetDays365() => Load(365);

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

    [RelayCommand]
    private void Close() => RequestClose?.Invoke(true);
}
