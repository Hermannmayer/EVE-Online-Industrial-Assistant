using Avalonia.Controls;
using Avalonia.Input.Platform;
using Eve.Application.Queries;
using Eve.Desktop.Dialogs;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Pages;
using ScottPlot;

namespace Eve.Desktop.Views.Pages.Query;

/// <summary>物品查询页 4 面板详情视图（28*:72* × 58*:42*）。</summary>
public partial class QueryDetailPane : UserControl
{
    private QueryPageViewModel? _vm;

    /// <summary>创建详情视图。</summary>
    public QueryDetailPane()
    {
        InitializeComponent();
        ApplyDarkTheme();

        CopySellPriceButton.Click += async (_, _) =>
        {
            if (_vm?.SellDepthOrders.FirstOrDefault() is { } top
                && TopLevel.GetTopLevel(this)?.Clipboard is { } cb)
            {
                await cb.SetTextAsync(top.PriceValue.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture));
                _vm.StatusText = $"已复制卖一单价：{top.PriceValue:N2}";
            }
        };

        CopyBuyPriceButton.Click += async (_, _) =>
        {
            if (_vm?.BuyDepthOrders.FirstOrDefault() is { } top
                && TopLevel.GetTopLevel(this)?.Clipboard is { } cb)
            {
                await cb.SetTextAsync(top.PriceValue.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture));
                _vm.StatusText = $"已复制买一单价：{top.PriceValue:N2}";
            }
        };
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.ItemDetailUpdated -= OnItemDetailUpdated;
            _vm.OpenHistoryChartRequested -= OnOpenHistoryChartRequested;
            _vm.CopyTextRequested -= OnCopyTextRequested;
        }

        _vm = DataContext as QueryPageViewModel;
        if (_vm is not null)
        {
            _vm.ItemDetailUpdated += OnItemDetailUpdated;
            _vm.OpenHistoryChartRequested += OnOpenHistoryChartRequested;
            _vm.CopyTextRequested += OnCopyTextRequested;
            OnItemDetailUpdated();
        }
    }

    private Color ResolvePlotColor(string resourceKey, Color fallback)
    {
        if (Avalonia.Application.Current?.TryGetResource(resourceKey, ActualThemeVariant, out var res) == true
            && res is Avalonia.Media.ISolidColorBrush brush)
        {
            var c = brush.Color;
            return new Color(c.R, c.G, c.B, c.A);
        }

        return fallback;
    }

    private void ApplyDarkTheme()
    {
        var bg = ResolvePlotColor("EveBgDark", Colors.Black);
        ItemHistoryPlot.Plot.FigureBackground.Color = bg;
        ItemHistoryPlot.Plot.DataBackground.Color = bg;
        ItemHistoryPlot.Plot.Axes.Color(ResolvePlotColor("EveTextSecondary", Colors.Gray));
        ItemHistoryPlot.Plot.Grid.MajorLineColor = ResolvePlotColor("EveBorder", Colors.DimGray);
    }

    private void OnItemDetailUpdated()
    {
        ItemHistoryPlot.Plot.Clear();
        ApplyDarkTheme();

        if (_vm is null || _vm.ItemHistoryPoints.Count == 0)
        {
            ItemHistoryPlot.Refresh();
            return;
        }

        var xs = _vm.ItemHistoryPoints.Select(static p => (double)p.Index).ToArray();
        var avgs = _vm.ItemHistoryPoints.Select(static p => p.Average).ToArray();

        var priceLine = ItemHistoryPlot.Plot.Add.Scatter(xs, avgs);
        priceLine.LegendText = "30日均价";
        priceLine.Color = ResolvePlotColor("EveAccentGreen", Colors.LimeGreen);
        priceLine.LineWidth = 2;

        ItemHistoryPlot.Plot.Axes.AutoScale();
        ItemHistoryPlot.Refresh();
    }

    private void OnOpenHistoryChartRequested(int typeId, string itemName, int regionId, IPriceHistoryQuery? historyQuery)
    {
        if (TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var win = new PriceHistoryChartWindow
        {
            DataContext = new PriceHistoryChartViewModel(typeId, itemName, regionId, historyQuery),
            Topmost = Eve.Desktop.Platform.WindowPinHelper.IsWindowTopmost(owner),
        };
        _ = win.ShowDialog<bool?>(owner);
    }

    private void OnCopyTextRequested(string text)
    {
        var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
        if (clipboard is not null)
        {
            _ = clipboard.SetTextAsync(text);
        }
    }
}
