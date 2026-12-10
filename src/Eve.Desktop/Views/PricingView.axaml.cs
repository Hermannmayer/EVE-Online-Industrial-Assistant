using Avalonia.Input.Platform;
using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>估价页视图。</summary>
public partial class PricingView : UserControl
{
    /// <summary>创建视图。</summary>
    public PricingView() => AvaloniaXamlLoader.Load(this);

    /// <summary>Copy the discounted sell prices to the clipboard.</summary>
    /// <param name="sender">The button.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// The text is built in the view model (pure, testable) and only written here: the
    /// presentation project must not reference Avalonia, and the clipboard is an Avalonia
    /// service.
    /// </remarks>
    private async void OnCopyPricesClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (DataContext is not Eve.Presentation.Pricing.PricingViewModel viewModel)
        {
            return;
        }

        var topLevel = Avalonia.Controls.TopLevel.GetTopLevel(this);
        if (topLevel?.Clipboard is null)
        {
            viewModel.StatusText = "剪贴板不可用。";
            return;
        }

        if (string.IsNullOrEmpty(viewModel.PriceClipboardText))
        {
            viewModel.StatusText = "没有可复制的价格：请先估价。";
            return;
        }

        try
        {
            await topLevel.Clipboard.SetTextAsync(viewModel.PriceClipboardText);
            var lines = viewModel.PriceClipboardText.Split('\n', StringSplitOptions.RemoveEmptyEntries).Length;
            viewModel.StatusText = $"已复制 {lines} 行价格（{viewModel.DiscountPercent:0.##}% 估值）。";
        }
        catch (InvalidOperationException)
        {
            viewModel.StatusText = "剪贴板写入失败（可能被其他程序占用）。";
        }
    }
}
