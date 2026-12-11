using System.Globalization;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Input.Platform;
using Avalonia.Interactivity;
using Eve.Desktop.Platform;
using Eve.Presentation.Procurement;

namespace Eve.Desktop.Dialogs;

/// <summary>Independent pinnable floating window for <see cref="ProcurementViewModel"/>.</summary>
public partial class ProcurementWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="ProcurementWindow"/>.</summary>
    public ProcurementWindow()
    {
        InitializeComponent();
        WindowPinHelper.AttachPinReassertion(this, () => PinCheckBox.IsChecked == true);
        PinCheckBox.IsCheckedChanged += (_, _) => WindowPinHelper.ApplyPin(this, PinCheckBox.IsChecked == true);

        CopyMultibuyButton.Click += async (_, _) =>
        {
            if (DataContext is not ProcurementViewModel vm || TopLevel.GetTopLevel(this)?.Clipboard is not { } cb)
            {
                return;
            }

            var lines = vm.ToBuy
                .Where(r => r.ToBuy > 0)
                .Select(r => $"{r.Name}* {r.ToBuy.ToString("F0", CultureInfo.InvariantCulture)}");
            var payload = string.Join(Environment.NewLine, lines);
            if (!string.IsNullOrEmpty(payload))
            {
                await cb.SetTextAsync(payload);
                _ = vm.ShowCopyHintAsync($"已复制 {vm.ToBuy.Count} 项多重购买清单");
            }
        };

        PasteWalletButton.Click += async (_, _) =>
        {
            if (DataContext is not ProcurementViewModel vm || TopLevel.GetTopLevel(this)?.Clipboard is not { } cb)
            {
                return;
            }

            var text = await cb.TryGetTextAsync();
            vm.ImportFromWalletText(text);
        };

        CloseButton.Click += (_, _) => Close(true);
        Opened += (_, _) =>
        {
            if (DataContext is ProcurementViewModel vm)
            {
                vm.EnsureLoaded();
            }
        };
    }

    private void OnToBuyValueChanged(object? sender, NumericUpDownValueChangedEventArgs e)
    {
        if (DataContext is ProcurementViewModel vm)
        {
            vm.RecalculateTotals();
        }
    }

    private async void OnRowDoubleTapped(object? sender, TappedEventArgs e)
    {
        if (DataContext is not ProcurementViewModel vm
            || sender is not Control { DataContext: ProcurementRowViewModel row }
            || TopLevel.GetTopLevel(this)?.Clipboard is not { } cb)
        {
            return;
        }

        await cb.SetTextAsync(row.Name);
        _ = vm.ShowCopyHintAsync($"已复制：{row.Name}");
    }

    private void OnRemoveRowClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is ProcurementViewModel vm && sender is Control { DataContext: ProcurementRowViewModel row })
        {
            vm.RemoveRowTemporary(row);
        }
    }

    private async void OnCopyQuantityClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not ProcurementViewModel vm
            || sender is not Control { DataContext: ProcurementRowViewModel row }
            || TopLevel.GetTopLevel(this)?.Clipboard is not { } cb)
        {
            return;
        }

        var qty = row.ToBuy.ToString("F0", CultureInfo.InvariantCulture);
        await cb.SetTextAsync(qty);
        _ = vm.ShowCopyHintAsync($"已复制数量：{qty}");
    }

    private async void OnCopyFullRowClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not ProcurementViewModel vm
            || sender is not Control { DataContext: ProcurementRowViewModel row }
            || TopLevel.GetTopLevel(this)?.Clipboard is not { } cb)
        {
            return;
        }

        var text = $"{row.Name}\t{row.ToBuy:F0}\t{row.PriceText}\t{row.TotalText}\t{row.VolumeText}";
        await cb.SetTextAsync(text);
        _ = vm.ShowCopyHintAsync($"已复制整行：{row.Name}");
    }
}
