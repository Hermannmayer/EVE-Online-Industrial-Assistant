using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Inventory;

/// <summary>库存页：10 列（与 v1 InvTableModel._HEADERS 一致）。</summary>
/// <remarks>
/// 当前只实现了 v1 十列里的前四列（图标/名称/库存数量/单个成本记录）加上机库列，
/// 其余六列（规划占用/规划剩余/缺口/占用资金/按卖单总价值/估值可信）依赖计划聚合
/// 与市场估值，等 P5 计划链路打通后再接。**不填假数据**，缺的列显示「—」。
/// </remarks>
public sealed partial class InventoryViewModel : ViewModelBase
{
    private readonly IInventoryQuery? _query;

    /// <summary>创建页面。</summary>
    /// <param name="query">库存查询；null 表示数据库不可用。</param>
    public InventoryViewModel(IInventoryQuery? query)
    {
        _query = query;
        if (query is null)
        {
            StatusText = "数据库不可用：请检查数据目录下的 user.db / reference.db";
        }
        else
        {
            StatusText = "就绪";
            Reload();
        }
    }

    /// <summary>库存行。</summary>
    public ObservableCollection<InventoryRowViewModel> Rows { get; } = [];

    /// <summary>状态栏。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>重新载入。</summary>
    /// <remarks>副作用：清空并重建 <see cref="Rows"/>。</remarks>
    [RelayCommand]
    public void Reload()
    {
        if (_query is null)
        {
            return;
        }

        try
        {
            var rows = _query.ListAll();
            Rows.Clear();
            foreach (var row in rows)
            {
                Rows.Add(new InventoryRowViewModel(row));
            }

            StatusText = string.Create(CultureInfo.InvariantCulture, $"共 {rows.Count} 行库存（10 列）");
        }
        catch (InvalidOperationException ex)
        {
            Rows.Clear();
            StatusText = "载入失败：" + ex.Message;
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            Rows.Clear();
            StatusText = "数据库查询失败：" + ex.Message;
        }
    }

    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}

/// <summary>库存表的一行，按 v1 的 10 列提供显示文本。</summary>
public sealed class InventoryRowViewModel
{
    private readonly InventoryRow _source;

    /// <summary>从查询行构造。</summary>
    /// <param name="source">查询行。</param>
    public InventoryRowViewModel(InventoryRow source)
    {
        ArgumentNullException.ThrowIfNull(source);
        _source = source;
    }

    /// <summary>v1 第 0 列：图标。</summary>
    public static string IconText => "—";

    /// <summary>v1 第 1 列：名称。</summary>
    public string Name => _source.ItemName ?? $"(未知物品 {_source.TypeId})";

    /// <summary>v1 第 2 列：库存数量。</summary>
    public string QuantityText => _source.Quantity.ToString("#,##0", CultureInfo.InvariantCulture);

    /// <summary>v1 第 3 列：单个成本记录。缺记录显示「—」而不是 0。</summary>
    public string CostPriceText => _source.CostPrice is null or 0
        ? "—"
        : _source.CostPrice.Value.ToString("#,##0.00", CultureInfo.InvariantCulture);

    /// <summary>v1 第 4 列：规划占用（待 P5 计划链路）。</summary>
    public static string PlannedUsageText => "—";

    /// <summary>v1 第 5 列：规划剩余（待 P5）。</summary>
    public static string PlannedRemainingText => "—";

    /// <summary>v1 第 6 列：缺口（待 P5）。</summary>
    public static string ShortfallText => "—";

    /// <summary>v1 第 7 列：占用资金（待 P5）。</summary>
    public static string LockedCapitalText => "—";

    /// <summary>v1 第 8 列：按卖单总价值（待 P5 市场估值）。</summary>
    public static string SellValueText => "—";

    /// <summary>v1 第 9 列：估值可信（三态，待 P5）。</summary>
    public static string ValueReliableText => "—";

    /// <summary>机库名（v1 十列里没有独立列，但列表需要能区分来源）。</summary>
    public string HangarName => _source.HangarName ?? $"(机库 {_source.HangarId})";
}
