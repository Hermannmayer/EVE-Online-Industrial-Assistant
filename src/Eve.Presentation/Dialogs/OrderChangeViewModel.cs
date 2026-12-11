using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Domain.Orders;

namespace Eve.Presentation.Dialogs;

/// <summary>Display row in <see cref="OrderChangeViewModel"/>.</summary>
public sealed record OrderChangeRow(
    string Category,
    string ItemName,
    string SideText,
    string PriceText,
    string VolumeText,
    string DeltaText,
    double DeltaValue);

/// <summary>ViewModel for <c>OrderChangeDialog</c> (订单变动确认弹窗).</summary>
public sealed partial class OrderChangeViewModel : ViewModelBase
{
    /// <summary>Optional close callback invoked by host window.</summary>
    public Action<bool?>? RequestClose { get; set; }

    /// <summary>Creates an order-change confirmation dialog.</summary>
    public OrderChangeViewModel(
        IReadOnlyList<OrderChange> changes,
        int importedCount,
        string initialWalletText = "")
    {
        ArgumentNullException.ThrowIfNull(changes);

        ImportedCount = importedCount;
        WalletText = initialWalletText;

        foreach (var c in changes)
        {
            var category = c.Kind switch
            {
                OrderChangeKind.Gone => c.Delta >= 0 ? "全部成交 / 撤单" : "买单成交 / 撤单",
                OrderChangeKind.Partial => "部分成交",
                _ => "其他变动",
            };

            Rows.Add(new OrderChangeRow(
                category,
                c.Name,
                c.IsBuy ? "买单" : "卖单",
                c.Price.ToString("N2", CultureInfo.InvariantCulture),
                c.Volume.ToString("N0", CultureInfo.InvariantCulture),
                c.Delta.ToString("+#,##0;-#,##0;0", CultureInfo.InvariantCulture) + " ISK",
                c.Delta));
        }

        var netDelta = changes.Sum(c => c.Delta);
        SummaryText = changes.Count > 0
            ? $"本次导入 {importedCount} 笔挂单，检测到 {changes.Count} 笔变动（净现金流 {netDelta:+#,##0;-#,##0;0} ISK）"
            : $"本次导入 {importedCount} 笔挂单，未检测到历史挂单变动";
    }

    /// <summary>Number of orders imported.</summary>
    public int ImportedCount { get; }

    /// <summary>Detected order change rows.</summary>
    public ObservableCollection<OrderChangeRow> Rows { get; } = [];

    /// <summary>Summary banner text.</summary>
    public string SummaryText { get; }

    /// <summary>Optional wallet balance input (ISK).</summary>
    [ObservableProperty]
    public partial string WalletText { get; set; } = string.Empty;

    [RelayCommand]
    private void Confirm() => RequestClose?.Invoke(true);

    [RelayCommand]
    private void Cancel() => RequestClose?.Invoke(false);
}
