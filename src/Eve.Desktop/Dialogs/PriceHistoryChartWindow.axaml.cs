using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>Modal ScottPlot price history chart window.</summary>
public partial class PriceHistoryChartWindow : Window
{
    private PriceHistoryChartViewModel? _vm;

    /// <summary>Initializes a new instance of <see cref="PriceHistoryChartWindow"/>.</summary>
    public PriceHistoryChartWindow()
    {
        InitializeComponent();
        Opened += (_, _) => _vm?.Load(_vm.Days);
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.PointsChanged -= OnPointsChanged;
        }

        _vm = DataContext as PriceHistoryChartViewModel;
        if (_vm is not null)
        {
            _vm.RequestClose = result => Close(result);
            _vm.PointsChanged += OnPointsChanged;
        }
    }

    private void OnPointsChanged(object? sender, EventArgs e)
    {
        ChartPlot.Plot.Clear();
        if (_vm is null || _vm.Points.Count == 0)
        {
            ChartPlot.Refresh();
            return;
        }

        var xs = Enumerable.Range(0, _vm.Points.Count).Select(static i => (double)i).ToArray();
        var avgs = _vm.Points.Select(static p => p.Average ?? 0.0).ToArray();

        var avgLine = ChartPlot.Plot.Add.Scatter(xs, avgs);
        avgLine.LegendText = "均价 (ISK)";

        ChartPlot.Plot.ShowLegend();
        ChartPlot.Plot.Axes.AutoScale();
        ChartPlot.Refresh();
    }
}
