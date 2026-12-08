using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Assets;

/// <summary>资产页：每日快照与「钱在哪」的四项拆分。</summary>
/// <remarks>
/// <para>
/// **四项拆分是这页的重点**：总资产只是一个数字，「库存 / 挂单 / 产线 / 钱包」各自的
/// 占比才回答「我的钱压在哪」。用户看到总额 55 亿时不会想到其中 38 亿在钱包里。
/// </para>
/// </remarks>
public sealed partial class AssetViewModel : ViewModelBase
{
    private readonly IAssetSnapshotQuery? _query;

    /// <summary>创建页面。</summary>
    /// <param name="query">快照查询。</param>
    public AssetViewModel(IAssetSnapshotQuery? query = null)
    {
        _query = query;
    }

    /// <summary>是否已做过首次加载。</summary>
    private bool _loaded;

    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>副作用：读 user 库。</remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>状态栏。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>最新总资产（已格式化）。</summary>
    [ObservableProperty]
    public partial string LatestTotal { get; set; } = "—";

    /// <summary>四项拆分的占比描述。</summary>
    [ObservableProperty]
    public partial string Breakdown { get; set; } = string.Empty;

    /// <summary>快照行。</summary>
    public ObservableCollection<AssetSnapshotViewModel> Rows { get; } = [];

    /// <summary>重新载入。</summary>
    /// <remarks>副作用：读 user 库（只读）。</remarks>
    [RelayCommand]
    public void Reload()
    {
        Rows.Clear();

        if (_query is null)
        {
            StatusText = "资产数据不可用：数据库未就绪。";
            LatestTotal = "—";
            return;
        }

        var rows = _query.ListRecent(90);
        if (rows.Count == 0)
        {
            // 空状态要说清「怎么才会有数据」，而不只是「没有数据」。
            StatusText = "还没有资产快照。快照由「记录今日资产」生成，需要先在库存页录入库存。";
            LatestTotal = "—";
            return;
        }

        foreach (var row in rows)
        {
            Rows.Add(new AssetSnapshotViewModel(row));
        }

        var latest = rows[0];
        LatestTotal = Format(latest.Total) + " ISK";
        Breakdown = BuildBreakdown(latest);
        StatusText = $"共 {rows.Count} 天快照，最新 {latest.Date}";
    }

    /// <summary>把四项拆成「占比」描述。</summary>
    private static string BuildBreakdown(AssetSnapshotRow row)
    {
        if (row.Total <= 0)
        {
            return string.Empty;
        }

        var parts = new List<string>();
        Append(parts, "钱包", row.Wallet, row.Total);
        Append(parts, "库存", row.Inventory, row.Total);
        Append(parts, "挂单", row.Orders, row.Total);
        Append(parts, "产线", row.LineValue, row.Total);

        return string.Join("　", parts);
    }

    private static void Append(List<string> parts, string label, double value, double total)
    {
        if (value <= 0)
        {
            return;
        }

        var share = value / total * 100;
        parts.Add($"{label} {share:0.#}%");
    }

    private static string Format(double value)
        => value.ToString("N0", CultureInfo.CurrentCulture);
}

/// <summary>资产快照的一行。</summary>
public sealed class AssetSnapshotViewModel
{
    /// <summary>创建一行。</summary>
    /// <param name="row">查询结果。</param>
    /// <remarks>
    /// **显示值与排序值分开存**：表格里显示带千分位的 <c>"1,234,567"</c>，
    /// 但排序必须按原始 <see cref="double"/>。
    /// 只存字符串的话，DataGrid 会按字符串排 —— <c>"9,000" &gt; "10,000"</c>，
    /// 于是「总资产」列排出来是错的，而它看起来「排了」，用户不会怀疑。
    /// </remarks>
    public AssetSnapshotViewModel(AssetSnapshotRow row)
    {
        ArgumentNullException.ThrowIfNull(row);

        Date = row.Date;

        TotalValue = row.Total;
        WalletValue = row.Wallet;
        InventoryValue = row.Inventory;
        OrdersValue = row.Orders;
        LineValueValue = row.LineValue;

        Total = Format(row.Total);
        Wallet = Format(row.Wallet);
        Inventory = Format(row.Inventory);
        Orders = Format(row.Orders);
        LineValue = Format(row.LineValue);
    }

    /// <summary>日期。</summary>
    public string Date { get; }

    /// <summary>总资产的原始数值（排序用）。</summary>
    public double TotalValue { get; }

    /// <summary>钱包的原始数值（排序用）。</summary>
    public double WalletValue { get; }

    /// <summary>库存的原始数值（排序用）。</summary>
    public double InventoryValue { get; }

    /// <summary>挂单的原始数值（排序用）。</summary>
    public double OrdersValue { get; }

    /// <summary>产线的原始数值（排序用）。</summary>
    public double LineValueValue { get; }

    /// <summary>总资产（已格式化，显示用）。</summary>
    public string Total { get; }

    /// <summary>钱包（已格式化，显示用）。</summary>
    public string Wallet { get; }

    /// <summary>库存（已格式化，显示用）。</summary>
    public string Inventory { get; }

    /// <summary>挂单（已格式化，显示用）。</summary>
    public string Orders { get; }

    /// <summary>产线（已格式化，显示用）。</summary>
    public string LineValue { get; }

    private static string Format(double value)
        => value.ToString("N0", CultureInfo.CurrentCulture);
}
