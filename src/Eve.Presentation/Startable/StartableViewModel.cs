using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;
using Eve.Domain.Analytics;

namespace Eve.Presentation.Startable;

/// <summary>可开工榜单的一行。</summary>
/// <param name="source">数据源。</param>
public sealed class StartableRowViewModel(StartableRow source) : ViewModelBase
{
    /// <summary>产物名。</summary>
    public string ProductName => string.IsNullOrWhiteSpace(source.ProductName)
        ? $"#{source.ProductTypeId}"
        : source.ProductName;

    /// <summary>可开工次数。</summary>
    /// <remarks>
    /// **0 是常态，不是异常**：实测本机 200 种蓝图里只有 1 种材料全齐。
    /// 这列的价值在于「哪些现在就真能开」，而不是「有多少不能开」。
    /// </remarks>
    public int Runs => source.Runs;

    /// <summary>是否现在就能开工（材料全齐）。</summary>
    public bool IsReady => source.Runs > 0;

    /// <summary>还差几种材料。</summary>
    /// <remarks>
    /// 这个数比「可跑 0」有用得多：它告诉用户「补上这 1 种就能开」，
    /// 而「可跑 0」只让人知道不行，不告诉他还差多少。
    /// </remarks>
    public int MissingKinds => source.Missing.Count;

    /// <summary>缺料种数。</summary>
    public string MissingCountText => source.Missing.Count == 0
        ? "0"
        : source.Missing.Count.ToString(CultureInfo.InvariantCulture);

    /// <summary>缺料明细（前几项 + 省略号）。</summary>
    /// <remarks>
    /// 只列前 3 项：完整清单可能有几十条，全铺开会把这一列撑爆，
    /// 而用户扫榜时只需要知道「大概缺什么」。
    /// </remarks>
    public string MissingDetailText
    {
        get
        {
            if (source.Missing.Count == 0)
            {
                return "材料齐备";
            }

            var parts = source.Missing
                .Take(3)
                .Select(m => $"{(string.IsNullOrWhiteSpace(m.Name) ? "#" + m.TypeId : m.Name)} 缺 {m.Shortfall:N0}");

            var text = string.Join("、", parts);
            return source.Missing.Count > 3 ? text + $"…等 {source.Missing.Count} 种" : text;
        }
    }

    /// <summary>材料成本。</summary>
    /// <remarks>缺价显示「—」而不是 0 —— 0 会让用户以为免费。</remarks>
    public string MaterialCostText => source.MaterialCost is > 0
        ? source.MaterialCost.Value.ToString("N0", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>产物估值。</summary>
    public string OutputValueText => source.OutputValue is > 0
        ? source.OutputValue.Value.ToString("N0", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>单次耗时。</summary>
    public string HoursText => source.HoursPerRun is > 0
        ? source.HoursPerRun.Value.ToString("0.0", CultureInfo.InvariantCulture) + " h"
        : "—";

    /// <summary>单次利润。</summary>
    /// <remarks>
    /// 任一端缺价时返回 null（显示「—」）——
    /// 用缺值算出的利润是假数，不能拿去决策。
    /// </remarks>
    public string ProfitText
    {
        get
        {
            if (source.MaterialCost is not > 0 || source.OutputValue is not > 0)
            {
                return "—";
            }

            var profit = source.OutputValue.Value - source.MaterialCost.Value;
            return profit.ToString("N0", CultureInfo.InvariantCulture);
        }
    }
}

/// <summary>可开工页：按现有库存反查能开工哪些蓝图。</summary>
/// <remarks>
/// v1 工业制造页有三种视图（数据视图 / 甘特图 / 可开工），v2 之前只有数据视图。
/// 本页补上「可开工」：数据层 <see cref="IStartableQuery"/> 早已实现并验证过，
/// 只是没有界面 —— 用户看不到等于缺失。
/// </remarks>
public sealed partial class StartableViewModel : ViewModelBase
{
    private readonly IStartableQuery? _startable;
    private readonly IInventoryQuery? _inventory;

    /// <summary>创建页面。</summary>
    /// <param name="startable">可开工查询；null 表示不可用。</param>
    /// <param name="inventory">库存来源；null 表示不可用。</param>
    public StartableViewModel(IStartableQuery? startable, IInventoryQuery? inventory)
    {
        _startable = startable;
        _inventory = inventory;
        StatusText = startable is null || inventory is null
            ? "数据库不可用：请检查数据目录"
            : "就绪";
    }

    /// <summary>榜单行。</summary>
    public ObservableCollection<StartableRowViewModel> Rows { get; } = [];

    /// <summary>状态栏文案。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>是否已做过首次加载。</summary>
    private bool _loaded;

    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>副作用：读 user 库与 bp 库。</remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>重新计算可开工榜单。</summary>
    /// <remarks>副作用：读 user 库（库存）与 bp 库（配方）。</remarks>
    [RelayCommand]
    public void Reload()
    {
        Rows.Clear();

        if (_startable is null || _inventory is null)
        {
            StatusText = "数据库不可用：请检查数据目录";
            return;
        }

        try
        {
            // 库存按 type_id 汇总（跨机库合并）：
            // 「能不能开工」看的是总量，不是某个机库单独的存量。
            var stock = _inventory.ListAll()
                .Where(row => row.Quantity > 0)
                .GroupBy(row => row.TypeId)
                .ToDictionary(g => g.Key, g => g.Sum(r => r.Quantity));

            if (stock.Count == 0)
            {
                // 明确说出来：0 条会被误读成「都不能做」，
                // 而实际是「库存里本来就没东西」——两种结论差别很大。
                StatusText = "库存为空，先去「库存」页录入或从 ESI 同步。";
                return;
            }

            foreach (var row in _startable.FindStartable(stock, 200))
            {
                Rows.Add(new StartableRowViewModel(row));
            }

            var ready = Rows.Count(r => r.IsReady);
            var nearMiss = Rows.Count(r => !r.IsReady && r.MissingKinds <= 2);

            StatusText = ready > 0
                ? $"库存 {stock.Count} 种 → {Rows.Count} 个蓝图，其中 {ready} 个现在就能开工"
                    + (nearMiss > 0 ? $"，另有 {nearMiss} 个只差 1-2 种材料" : string.Empty)
                : $"库存 {stock.Count} 种 → {Rows.Count} 个蓝图，暂无材料齐备的"
                    + (nearMiss > 0 ? $"（{nearMiss} 个只差 1-2 种材料，补料即可开工）" : string.Empty);
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    /// <summary>判断异常是否来自 SQLite。</summary>
    /// <param name="exception">异常。</param>
    /// <returns>是数据库异常时为 true。</returns>
    /// <remarks>
    /// 按类型命名空间判断而不是引用 SqliteException：
    /// Presentation 层不引用 Microsoft.Data.Sqlite（分层护栏）。
    /// </remarks>
    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}

