using Avalonia.Controls;
using Avalonia.Input.Platform;
using Eve.Presentation.Pages;
using ScottPlot;

namespace Eve.Desktop.Views.Pages.Query;

/// <summary>物品查询页空闲态仪表盘（22* : 54* : 24*）。</summary>
public partial class QueryDashboardPane : UserControl
{
    private QueryPageViewModel? _vm;

    /// <summary>创建仪表盘视图。</summary>
    public QueryDashboardPane()
    {
        InitializeComponent();
        ApplyDarkTheme();

        ImportOrdersClipboardButton.Click += async (_, _) =>
        {
            if (_vm is not null && TopLevel.GetTopLevel(this)?.Clipboard is { } cb)
            {
                var text = await cb.TryGetTextAsync();
                await _vm.ImportOrdersFromClipboardAsync(text).ConfigureAwait(true);
            }
        };
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.AssetChartUpdated -= OnAssetChartUpdated;
        }

        _vm = DataContext as QueryPageViewModel;
        if (_vm is not null)
        {
            _vm.AssetChartUpdated += OnAssetChartUpdated;
            OnAssetChartUpdated();
        }
    }

    private ScottPlot.Color ResolvePlotColor(string resourceKey, ScottPlot.Color fallback)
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
        AssetPlot.Plot.FigureBackground.Color = bg;
        AssetPlot.Plot.DataBackground.Color = bg;
        AssetPlot.Plot.Axes.Color(ResolvePlotColor("EveTextSecondary", Colors.Gray));
        AssetPlot.Plot.Grid.MajorLineColor = ResolvePlotColor("EveBorder", Colors.DimGray);
    }

    private void OnAssetChartUpdated()
    {
        AssetPlot.Plot.Clear();
        ApplyDarkTheme();

        if (_vm is null || _vm.AssetHistoryPoints.Count == 0)
        {
            AssetPlot.Refresh();
            return;
        }

        var xs = _vm.AssetHistoryPoints.Select(static p => p.Date.ToOADate()).ToArray();

        if (_vm.ShowTotalSeries)
        {
            var line = AssetPlot.Plot.Add.Scatter(xs, _vm.AssetHistoryPoints.Select(static p => p.TotalIsk).ToArray());
            line.LegendText = "总资产";
            line.Color = ResolvePlotColor("EveAccentGreen", Colors.LimeGreen);
            line.LineWidth = 2;
        }

        if (_vm.ShowOrdersSeries)
        {
            var line = AssetPlot.Plot.Add.Scatter(xs, _vm.AssetHistoryPoints.Select(static p => p.OrdersIsk).ToArray());
            line.LegendText = "挂单金额";
            line.Color = Colors.CornflowerBlue;
            line.LineWidth = 1.6f;
        }

        if (_vm.ShowInventorySeries)
        {
            var line = AssetPlot.Plot.Add.Scatter(xs, _vm.AssetHistoryPoints.Select(static p => p.InventoryIsk).ToArray());
            line.LegendText = "库存材料";
            line.Color = Colors.Orange;
            line.LineWidth = 1.6f;
        }

        if (_vm.ShowLineValueSeries)
        {
            var line = AssetPlot.Plot.Add.Scatter(xs, _vm.AssetHistoryPoints.Select(static p => p.LineValueIsk).ToArray());
            line.LegendText = "产线价值";
            line.Color = Colors.MediumPurple;
            line.LineWidth = 1.6f;
        }

        if (_vm.ShowWalletSeries)
        {
            var line = AssetPlot.Plot.Add.Scatter(xs, _vm.AssetHistoryPoints.Select(static p => p.WalletIsk).ToArray());
            line.LegendText = "钱包余额";
            line.Color = Colors.Gold;
            line.LineWidth = 1.6f;
        }

        AssetPlot.Plot.Axes.DateTimeTicksBottom();
        AssetPlot.Plot.Axes.AutoScale();
        AssetPlot.Refresh();
    }
}
