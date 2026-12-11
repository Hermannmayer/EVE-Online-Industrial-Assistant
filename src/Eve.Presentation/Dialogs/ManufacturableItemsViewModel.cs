using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Dialogs;

/// <summary>ViewModel for non-modal singleton <c>ManufacturableItemsWindow</c> (可制造物品浏览器).</summary>
public sealed partial class ManufacturableItemsViewModel : ViewModelBase
{
    private readonly IScoringQuery? _scoringQuery;
    private readonly Action<ScoredItemRow>? _onCreatePlan;
    private readonly Action<ScoredItemRow>? _onViewBom;
    private IReadOnlyList<ScoredItemRow> _all = [];

    public event Action<string>? CopyRequested;

    public ManufacturableItemsViewModel(
        IScoringQuery? scoringQuery = null,
        Action<ScoredItemRow>? onCreatePlan = null,
        Action<ScoredItemRow>? onViewBom = null)
    {
        _scoringQuery = scoringQuery;
        _onCreatePlan = onCreatePlan;
        _onViewBom = onViewBom;

        Columns =
        [
            new("Name", "产物名称", nameof(ScoredItemRow.Name), nameof(ScoredItemRow.Name), 180, EveColumnWidthMode.Star),
            new("Score", "制造评分", nameof(ScoredItemRow.Score), nameof(ScoredItemRow.Score), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EvePrimary", IsNumeric: true),
            new("ProfitPerRun", "单轮利润", nameof(ScoredItemRow.ProfitPerRun), nameof(ScoredItemRow.ProfitPerRun), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
            new("MarginPercent", "毛利率%", nameof(ScoredItemRow.MarginPercent), nameof(ScoredItemRow.MarginPercent), 78, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
            new("IskPerHour", "ISK/h", nameof(ScoredItemRow.IskPerHour), nameof(ScoredItemRow.IskPerHour), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
            new("Status", "结论", nameof(ScoredItemRow.Status), nameof(ScoredItemRow.Status), 72, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        ];

        ContextMenuItems =
        [
            new("加入制造计划", AddSelectedToPlanCommand),
            new("查看制造材料 (BOM)", ViewSelectedBomCommand),
            new("复制名称", CopySelectedRowCommand),
        ];

        Reload();
    }

    public IReadOnlyList<EveGridColumnSpec> Columns { get; }
    public IReadOnlyList<EveContextMenuItem> ContextMenuItems { get; }
    public ObservableCollection<ScoredItemRow> Rows { get; } = [];

    [ObservableProperty]
    public partial ScoredItemRow? SelectedRow { get; set; }

    [ObservableProperty]
    public partial string SearchKeyword { get; set; } = string.Empty;

    [ObservableProperty]
    public partial decimal MinScore { get; set; }

    [ObservableProperty]
    public partial bool IsPinned { get; set; }

    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪";

    partial void OnSearchKeywordChanged(string value) => ApplyFilter();
    partial void OnMinScoreChanged(decimal value) => ApplyFilter();

    [RelayCommand]
    public void Reload()
    {
        if (_scoringQuery is null)
        {
            StatusText = "制造评分查询未连接";
            return;
        }

        _all = _scoringQuery.Scan(new ScoringParams());
        ApplyFilter();
    }

    private void ApplyFilter()
    {
        Rows.Clear();
        var kw = SearchKeyword.Trim();
        foreach (var r in _all)
        {
            if (r.Score < (double)MinScore)
            {
                continue;
            }

            if (!string.IsNullOrEmpty(kw) && !r.Name.Contains(kw, StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }

            Rows.Add(r);
        }

        StatusText = $"共 {Rows.Count} 项可制造物品";
    }

    [RelayCommand]
    private void AddSelectedToPlan()
    {
        if (SelectedRow is null)
        {
            return;
        }

        _onCreatePlan?.Invoke(SelectedRow);
        StatusText = $"已加入制造计划：{SelectedRow.Name}";
    }

    [RelayCommand]
    private void ViewSelectedBom()
    {
        if (SelectedRow is null)
        {
            return;
        }

        _onViewBom?.Invoke(SelectedRow);
    }

    [RelayCommand]
    private void CopySelectedRow()
    {
        if (SelectedRow is null)
        {
            return;
        }

        var tsv = string.Join('\t',
            SelectedRow.Name,
            SelectedRow.Score.ToString("N1", CultureInfo.InvariantCulture),
            SelectedRow.ProfitPerRun.ToString("N0", CultureInfo.InvariantCulture),
            SelectedRow.MarginPercent.ToString("N1", CultureInfo.InvariantCulture) + "%",
            SelectedRow.IskPerHour.ToString("N0", CultureInfo.InvariantCulture));
        CopyRequested?.Invoke(tsv);
        StatusText = $"已复制：{SelectedRow.Name}";
    }
}
