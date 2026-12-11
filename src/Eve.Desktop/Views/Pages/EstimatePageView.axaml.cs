using Avalonia.Controls;
using Avalonia.Input.Platform;
using Eve.Presentation.Pages;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 2：估价视图（2 行 3 组工具栏 + 精确 8 列 + 底部 3 区汇总）。</summary>
public partial class EstimatePageView : UserControl
{
    private EstimatePageViewModel? _vm;

    /// <summary>创建估价视图。</summary>
    public EstimatePageView()
    {
        InitializeComponent();

        PasteButton.Click += async (_, _) =>
        {
            if (DataContext is not EstimatePageViewModel vm)
            {
                return;
            }

            var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
            var text = clipboard is not null ? await clipboard.TryGetTextAsync().ConfigureAwait(true) : null;
            vm.PasteFromClipboardText(text);
        };

        CopySellButton.Click += async (_, _) =>
        {
            if (DataContext is EstimatePageViewModel vm && TopLevel.GetTopLevel(this)?.Clipboard is { } cb)
            {
                var text = vm.GetSellClipboardTotal();
                await cb.SetTextAsync(text);
                vm.Pricing.StatusText = $"已复制卖价合计：{text}";
            }
        };

        CopyBuyButton.Click += async (_, _) =>
        {
            if (DataContext is EstimatePageViewModel vm && TopLevel.GetTopLevel(this)?.Clipboard is { } cb)
            {
                var text = vm.GetBuyClipboardTotal();
                await cb.SetTextAsync(text);
                vm.Pricing.StatusText = $"已复制买价合计：{text}";
            }
        };

        EstimateGrid.DoubleTapped += (_, _) =>
        {
            if (DataContext is EstimatePageViewModel vm)
            {
                vm.BeginEditQuantityCommand.Execute(null);
            }
        };
    }

    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.CopyRequested -= OnCopyRequested;
        }

        _vm = DataContext as EstimatePageViewModel;
        if (_vm is not null)
        {
            _vm.CopyRequested += OnCopyRequested;
        }
    }

    private async void OnCopyRequested(string text)
    {
        if (TopLevel.GetTopLevel(this)?.Clipboard is { } cb)
        {
            await cb.SetTextAsync(text);
        }
    }
}
