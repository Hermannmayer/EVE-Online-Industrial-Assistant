using Avalonia.Controls;
using Eve.Presentation.Pages;
using ScottPlot;

namespace Eve.Desktop.Views.Pages.Query;

/// <summary>物品查询页空闲态仪表盘（24* : 52* : 34*）。</summary>
public partial class QueryDashboardPane : UserControl
{
    private QueryPageViewModel? _vm;

    /// <summary>创建仪表盘视图。</summary>
    public QueryDashboardPane()
    {
        InitializeComponent();
        ApplyDarkTheme();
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
        var ys = _vm.AssetHistoryPoints.Select(static p => p.TotalIsk).ToArray();

        var line = AssetPlot.Plot.Add.Scatter(xs, ys);
        line.LegendText = "总资产 (ISK)";
        line.Color = ResolvePlotColor("EveAccentGreen", Colors.LimeGreen);
        line.LineWidth = 2;

        AssetPlot.Plot.Axes.DateTimeTicksBottom();
        AssetPlot.Plot.Axes.AutoScale();
        AssetPlot.Refresh();
    }
}
