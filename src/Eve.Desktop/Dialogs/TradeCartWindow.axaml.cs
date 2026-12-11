using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Input.Platform;
using Avalonia.Interactivity;
using Eve.Desktop.Platform;
using Eve.Presentation.Cart;

namespace Eve.Desktop.Dialogs;

/// <summary>独立可置顶贸易购物车浮窗（会话级置顶，默认不置顶）。</summary>
public partial class TradeCartWindow : Window
{
    /// <summary>创建购物车浮窗。</summary>
    public TradeCartWindow()
    {
        InitializeComponent();
        WindowPinHelper.AttachPinReassertion(this, () => PinCheckBox.IsChecked == true);
        PinCheckBox.IsCheckedChanged += (_, _) => WindowPinHelper.ApplyPin(this, PinCheckBox.IsChecked == true);
        Opened += (_, _) =>
        {
            if (DataContext is CartViewModel vm)
            {
                vm.EnsureLoaded();
            }
        };
    }

    private void OnQuantityValueChanged(object? sender, NumericUpDownValueChangedEventArgs e)
    {
        if (DataContext is CartViewModel vm && sender is Control { DataContext: CartLineViewModel line })
        {
            vm.UpdateQuantity(line);
        }
    }

    private void OnPurchasedCheckClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is CartViewModel vm && sender is Control { DataContext: CartLineViewModel line })
        {
            vm.TogglePurchasedCommand.Execute(line);
        }
    }

    private async void OnLineNameDoubleTapped(object? sender, TappedEventArgs e)
    {
        if (sender is Control { DataContext: CartLineViewModel line })
        {
            await CopyNameAsync(line);
        }
    }

    private async void OnCopyLineNameClick(object? sender, RoutedEventArgs e)
    {
        if (sender is Control { DataContext: CartLineViewModel line })
        {
            await CopyNameAsync(line);
        }
    }

    private void OnRemoveLineClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is CartViewModel vm && sender is Control { DataContext: CartLineViewModel line })
        {
            vm.RemoveLineCommand.Execute(line);
        }
    }

    private async Task CopyNameAsync(CartLineViewModel line)
    {
        var cb = TopLevel.GetTopLevel(this)?.Clipboard;
        if (cb is not null)
        {
            await cb.SetTextAsync(line.Name);
        }

        if (DataContext is CartViewModel vm)
        {
            vm.CopyHintText = $"已复制：{line.Name}";
        }
    }
}
