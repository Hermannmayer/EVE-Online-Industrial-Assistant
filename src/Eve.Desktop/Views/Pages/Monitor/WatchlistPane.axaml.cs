using Avalonia.Controls;
using Eve.Presentation.Pages;
using ScottPlot;

namespace Eve.Desktop.Views.Pages.Monitor;

/// <summary>市场监控 - 关注物品左卡右详视图。</summary>
public partial class WatchlistPane : UserControl
{
    private MarketMonitorPageViewModel? _vm;

    /// <summary>创建关注物品视图。</summary>
    public WatchlistPane()
    {
        InitializeComponent();
        ApplyDarkTheme();
        Loaded += (_, _) => OnWatchlistChartUpdated();

        WatchlistSuggestList.SelectionChanged += (_, _) =>
        {
            if (_vm is not null && WatchlistSuggestList.SelectedItem is QuerySuggestItem item)
            {
                _vm.SelectWatchlistSuggestionCommand.Execute(item);
                WatchlistSuggestList.SelectedItem = null;
            }
        };
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.WatchlistChartUpdated -= OnWatchlistChartUpdated;
        }

        _vm = DataContext as MarketMonitorPageViewModel;
        if (_vm is not null)
        {
            _vm.WatchlistChartUpdated += OnWatchlistChartUpdated;
            OnWatchlistChartUpdated();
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
        WatchlistPlot.Plot.FigureBackground.Color = bg;
        WatchlistPlot.Plot.DataBackground.Color = bg;
        WatchlistPlot.Plot.Axes.Color(ResolvePlotColor("EveTextSecondary", Colors.Gray));
        WatchlistPlot.Plot.Grid.MajorLineColor = ResolvePlotColor("EveBorder", Colors.DimGray);
    }

    private void OnWatchlistChartUpdated()
    {
        if (!IsLoaded)
        {
            return;
        }

        WatchlistPlot.Plot.Clear();
        ApplyDarkTheme();

        if (_vm is null || _vm.SelectedWatchlistRow is null)
        {
            WatchlistPlot.Refresh();
            return;
        }

        var prices = _vm.WatchlistHistory90d
            .Where(static p => p.Average is > 0)
            .Select(static p => p.Average!.Value)
            .ToArray();

        if (prices.Length > 0)
        {
            var xs = Enumerable.Range(0, prices.Length).Select(static i => (double)i).ToArray();
            var line = WatchlistPlot.Plot.Add.Scatter(xs, prices);
            line.Color = ResolvePlotColor("EvePrimary", Colors.DeepSkyBlue);
            line.LineWidth = 2f;
            line.MarkerSize = 0f;
            line.LegendText = _vm.SelectedWatchlistRow.ItemName;
        }

        if (_vm.WatchlistAlertHigh is > 0)
        {
            var highLine = WatchlistPlot.Plot.Add.HorizontalLine(_vm.WatchlistAlertHigh.Value);
            highLine.Color = ResolvePlotColor("EveAccentRed", Colors.IndianRed);
            highLine.LineWidth = 1.5f;
            highLine.LinePattern = LinePattern.Dashed;
            highLine.LegendText = "高价预警";
        }

        if (_vm.WatchlistAlertLow is > 0)
        {
            var lowLine = WatchlistPlot.Plot.Add.HorizontalLine(_vm.WatchlistAlertLow.Value);
            lowLine.Color = ResolvePlotColor("EveAccentGreen", Colors.LimeGreen);
            lowLine.LineWidth = 1.5f;
            lowLine.LinePattern = LinePattern.Dashed;
            lowLine.LegendText = "低价预警";
        }

        WatchlistPlot.Plot.Axes.AutoScale();
        WatchlistPlot.Refresh();
    }

    private void OnSetBuyThresholdClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (_vm is not null && sender is MenuItem { DataContext: Eve.Presentation.Watchlist.WatchlistRowViewModel row })
        {
            _vm.SetWatchlistBuyThresholdCommand.Execute(row);
        }
    }

    private void OnSetSellThresholdClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (_vm is not null && sender is MenuItem { DataContext: Eve.Presentation.Watchlist.WatchlistRowViewModel row })
        {
            _vm.SetWatchlistSellThresholdCommand.Execute(row);
        }
    }

    private void OnDeleteWatchlistClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (_vm is not null && sender is MenuItem { DataContext: Eve.Presentation.Watchlist.WatchlistRowViewModel row })
        {
            _vm.DeleteWatchlistItemCommand.Execute(row);
        }
    }
}
