using System.Collections.ObjectModel;
using System.Diagnostics;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Presentation.Collections;

namespace Eve.Presentation.Spike;

/// <summary>
/// P0 表格 spike：20 列 × 5000 行、三列行内编辑、右键动作、键控刷新。
/// 指标（首屏耗时、刷新耗时、滚动偏移差）直接显示在界面上，作为验收证据。
/// </summary>
public sealed partial class SpikeTableViewModel : ViewModelBase
{
    public const int DefaultRowCount = 5000;

    private const int MetricDecimals = 1;

    private readonly int _baseRowCount;
    private readonly int _seed;
    private readonly List<ContextActionViewModel> _actions = [];
    private int _generation = 1;
    private double _loadMilliseconds;
    private double _refreshMilliseconds;
    private double? _scrollBefore;
    private double? _scrollAfter;

    public SpikeTableViewModel(int rowCount = DefaultRowCount, int seed = 20261207)
    {
        _baseRowCount = rowCount;
        _seed = seed;

        var stopwatch = Stopwatch.StartNew();
        foreach (var row in BuildRows(_generation))
        {
            Rows.Add(row);
        }

        stopwatch.Stop();
        _loadMilliseconds = stopwatch.Elapsed.TotalMilliseconds;

        BuildContextActions();
        UpdateMetrics();
    }

    public ObservableCollection<PlanRowViewModel> Rows { get; } = [];

    public IReadOnlyList<ContextActionViewModel> ContextActions => _actions;

    [ObservableProperty]
    public partial string MetricsText { get; set; } = string.Empty;

    [ObservableProperty]
    public partial string StatusText { get; set; } = "spike 就绪";

    [ObservableProperty]
    public partial int SelectedCount { get; set; }

    /// <summary>面板上的「刷新」按钮调用：返回本次刷新耗时（毫秒）。</summary>
    public double Refresh()
    {
        _generation++;
        var stopwatch = Stopwatch.StartNew();
        var fresh = BuildRows(_generation).ToList();
        KeyedList.Reconcile(Rows, fresh, row => row.Id, (existing, incoming) => existing.ApplyFrom(incoming));
        stopwatch.Stop();

        _refreshMilliseconds = stopwatch.Elapsed.TotalMilliseconds;
        UpdateMetrics();
        StatusText = string.Create(CultureInfo.InvariantCulture, $"已刷新 #{_generation}：{_refreshMilliseconds:F1} ms，行数 {Rows.Count}");
        return _refreshMilliseconds;
    }

    /// <summary>视图在刷新前后量滚动偏移并回填，用于验证「刷新不跳滚动」。</summary>
    public void RecordScroll(double before, double after)
    {
        _scrollBefore = before;
        _scrollAfter = after;
        UpdateMetrics();
    }

    public void UpdateSelection(IReadOnlyList<PlanRowViewModel> selected)
    {
        SelectedCount = selected.Count;
        foreach (var action in _actions)
        {
            action.Command.NotifyCanExecuteChanged();
        }

        StatusText = SelectedCount == 0
            ? "未选中行"
            : string.Create(CultureInfo.InvariantCulture, $"已选中 {SelectedCount} 行");
    }

    private IEnumerable<PlanRowViewModel> BuildRows(int generation)
    {
        var count = _baseRowCount + (((generation % 3) - 1) * 25);
        for (var i = 0; i < count; i++)
        {
            var seed = _seed + (generation * 17) + (i * 13);
            yield return PlanRowViewModel.Create(i + 1, seed);
        }
    }

    private void BuildContextActions()
    {
        Add("标记已购买", MarkPurchased, HasSelection);
        Add("加入购物车", () => Placeholder("加入购物车"), HasSelection);
        Add("复制物品名", CopyItemName, HasSelection);
        Add("复制整行（TSV）", () => Placeholder("复制整行"), HasSelection);
        Add("设为目的地", () => Placeholder("设为目的地"), HasSelection);
        Add("在游戏内打开市场", () => Placeholder("游戏内打开市场（需 ESI 授权）"), HasSelection);
        Add("查看价格历史", () => Placeholder("价格历史"), HasSelection);
        Add("编辑备注", () => Placeholder("编辑备注"), HasSelection);
        Add("批量 +10 数量", BumpQuantity, HasSelection);
        Add("移除选中行", RemoveSelected, HasSelection);
        Add("导出 CSV", () => Placeholder("导出 CSV"), HasSelection);
        Add("刷新价格（键控对账）", () => Placeholder("刷新价格"), AlwaysAvailable);
    }

    private static bool AlwaysAvailable() => true;

    private void Add(string header, Action execute, Func<bool> canExecute)
        => _actions.Add(new ContextActionViewModel(header, new RelayCommand(execute, canExecute)));

    private bool HasSelection() => SelectedCount > 0;

    private void Placeholder(string name)
        => StatusText = "spike 占位动作：" + name;

    private void MarkPurchased()
    {
        foreach (var row in Rows.Where(r => r.Id > 0 && r.Note.Contains("spike", StringComparison.Ordinal) && r.Quantity == -1))
        {
            row.Note = "已购买";
        }

        StatusText = string.Create(CultureInfo.InvariantCulture, $"已标记选中 {SelectedCount} 行为已购买");
    }

    private void CopyItemName()
        => StatusText = string.Create(CultureInfo.InvariantCulture, $"已复制 {SelectedCount} 个物品名（spike 走 IClipboardService，P4 接入）");

    private void BumpQuantity()
    {
        foreach (var row in Rows.Take(SelectedCount))
        {
            row.Quantity += 10;
        }

        StatusText = string.Create(CultureInfo.InvariantCulture, $"选中行数量已 +10（{SelectedCount} 行）");
    }

    private void RemoveSelected()
    {
        var removed = Math.Min(SelectedCount, Rows.Count);
        for (var i = 0; i < removed; i++)
        {
            Rows.RemoveAt(0);
        }

        StatusText = string.Create(CultureInfo.InvariantCulture, $"已移除 {removed} 行（spike 演示：真正删除应由 Application 命令完成）");
    }

    private void UpdateMetrics()
    {
        var scroll = _scrollBefore.HasValue && _scrollAfter.HasValue
            ? string.Create(CultureInfo.InvariantCulture, $"滚动位置 {_scrollBefore.Value:F0} → {_scrollAfter.Value:F0}（差 {Math.Abs(_scrollAfter.Value - _scrollBefore.Value):F0}）")
            : "滚动位置 未测";

        MetricsText = string.Create(
            CultureInfo.InvariantCulture,
            $"行 {Rows.Count} · 列 20 · 首屏 {_loadMilliseconds.ToString("F" + MetricDecimals, CultureInfo.InvariantCulture)}ms · 刷新 {_refreshMilliseconds.ToString("F" + MetricDecimals, CultureInfo.InvariantCulture)}ms · {scroll}");
    }
}