using System.Collections.ObjectModel;
using System.Diagnostics;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Presentation.Collections;
using Eve.Presentation.Tables;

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
    private readonly List<PlanRowViewModel> _selected = [];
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

        Table = new TableState("spike.plans", ColumnDefinitions);
        BuildContextActions();
        UpdateMetrics();
    }

    /// <summary>spike 的 20 列定义。Key 与视图列一一对应，用于列状态持久化与回放。</summary>
    public static readonly IReadOnlyList<TableColumnDefinition> ColumnDefinitions =
    [
        new("id", "序号", 60, true),
        new("item", "物品", 150, true),
        new("category", "分组", 100, true),
        new("quantity", "数量", 80, true),
        new("unitPrice", "单价", 100, true),
        new("materialCost", "材料费", 100, true),
        new("installCost", "安装费", 90, true),
        new("tax", "税", 80, true),
        new("unitCost", "单件成本", 100, true),
        new("unitSell", "单件售价", 100, true),
        new("unitProfit", "单件利润", 100, true),
        new("margin", "利润率", 80, true),
        new("totalValue", "总额", 110, true),
        new("status", "状态", 80, true),
        new("character", "人物", 110, true),
        new("note", "备注", 160, true),
        new("facility", "设施", 110, true),
        new("system", "星系", 90, true),
        new("days", "交期", 80, true),
        new("risk", "风险", 70, true),
    ];

    /// <summary>列与排序状态；实例恒定，视图构造时绑一次即可。</summary>
    public TableState Table { get; }

    /// <summary>20 列的稳定 Key，顺序与视图列一致。</summary>
    public IReadOnlyList<string> ColumnKeys { get; } = ColumnDefinitions.Select(d => d.Key).ToArray();

    /// <summary>把视图上某列的显隐写回列状态（切列后调用）。</summary>
    /// <param name="columnKey">列稳定 Key。</param>
    /// <param name="visible">当前是否可见。</param>
    /// <returns>无返回值。</returns>
    /// <remarks>副作用：更新 TableState 中对应列的 IsVisible。</remarks>
    public void RecordColumnVisibility(string columnKey, bool visible)
    {
        if (Table.TryGetColumn(columnKey, out var column) && column is not null && column.IsVisible != visible)
        {
            column.IsVisible = visible;
        }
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
        _selected.Clear();
        _selected.AddRange(selected);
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
        foreach (var row in _selected)
        {
            row.OverrideStatus("已购买");
        }

        StatusText = string.Create(CultureInfo.InvariantCulture, $"已标记选中 {_selected.Count} 行为已购买");
    }

    private void CopyItemName()
        => StatusText = string.Create(CultureInfo.InvariantCulture, $"已复制 {SelectedCount} 个物品名（spike 走 IClipboardService，P4 接入）");

    private void BumpQuantity()
    {
        foreach (var row in _selected)
        {
            row.Quantity += 10;
        }

        StatusText = string.Create(CultureInfo.InvariantCulture, $"选中行数量已 +10（{SelectedCount} 行）");
    }

    private void RemoveSelected()
    {
        var removed = 0;
        foreach (var row in _selected.ToList())
        {
            if (Rows.Remove(row))
            {
                removed++;
            }
        }

        _selected.Clear();
        SelectedCount = 0;
        UpdateMetrics();
        StatusText = string.Create(CultureInfo.InvariantCulture, $"已移除 {removed} 行（spike 演示：真正删除应由 Application 命令完成）");
    }

    /// <summary>把选中行按 TSV 复制到剪贴板（视图调用；spike 阶段先落在状态栏）。</summary>
    /// <returns>制表符分隔的文本行；无选中时返回空串。</returns>
    /// <remarks>只读，无副作用（实际写剪贴板由视图完成）。</remarks>
    public string BuildSelectionTsv()
        => string.Join(
            "\n",
            _selected.Select(row => string.Join(
                "\t",
                new[] { row.Id.ToString(CultureInfo.InvariantCulture), row.Item, row.Quantity.ToString(CultureInfo.InvariantCulture), row.UnitPriceText, row.Note })));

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