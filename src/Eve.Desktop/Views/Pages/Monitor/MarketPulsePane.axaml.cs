using Avalonia.Controls;
using Avalonia.Input.Platform;
using Eve.Presentation.Pages;
using Eve.Presentation.Pulse;
using ScottPlot;

namespace Eve.Desktop.Views.Pages.Monitor;

/// <summary>市场监控 - 大盘 8 区与 560px BOM 传导抽屉。</summary>
public partial class MarketPulsePane : UserControl
{
    private MarketMonitorPageViewModel? _vm;

    /// <summary>创建大盘面板。</summary>
    public MarketPulsePane()
    {
        InitializeComponent();
        ApplyDarkTheme();
        Loaded += (_, _) => OnIndexChartUpdated();

        GainersGrid.RowDoubleClickCommand = new CommunityToolkit.Mvvm.Input.RelayCommand<MoverRowViewModel>(row =>
        {
            _vm?.OpenBomForMoverCommand.Execute(row);
        });
        LosersGrid.RowDoubleClickCommand = new CommunityToolkit.Mvvm.Input.RelayCommand<MoverRowViewModel>(row =>
        {
            _vm?.OpenBomForMoverCommand.Execute(row);
        });
        CopyDrawerItemNameButton.Click += async (_, _) =>
        {
            if (_vm is not null && TopLevel.GetTopLevel(this)?.Clipboard is { } cb)
            {
                await cb.SetTextAsync(_vm.DrawerItemName);
                _vm.Chain.StatusText = $"已复制物品名：{_vm.DrawerItemName}";
            }
        };
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.IndexChartUpdated -= OnIndexChartUpdated;
        }

        _vm = DataContext as MarketMonitorPageViewModel;
        if (_vm is not null)
        {
            _vm.IndexChartUpdated += OnIndexChartUpdated;
            OnIndexChartUpdated();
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
        MerIndexPlot.Plot.FigureBackground.Color = bg;
        MerIndexPlot.Plot.DataBackground.Color = bg;
        MerIndexPlot.Plot.Axes.Color(ResolvePlotColor("EveTextSecondary", Colors.Gray));
        MerIndexPlot.Plot.Grid.MajorLineColor = ResolvePlotColor("EveBorder", Colors.DimGray);
    }

    private void OnIndexChartUpdated()
    {
        if (!IsLoaded)
        {
            return;
        }

        MerIndexPlot.Plot.Clear();
        ApplyDarkTheme();

        if (_vm is null || _vm.IndexSeries.Count == 0)
        {
            MerIndexPlot.Refresh();
            return;
        }

        Color[] palette =
        [
            ResolvePlotColor("EveAccentGreen", Colors.LimeGreen),
            ResolvePlotColor("EvePrimary", Colors.DeepSkyBlue),
            ResolvePlotColor("EveAccentOrange", Colors.Orange),
            ResolvePlotColor("EveAccentRed", Colors.IndianRed),
            Colors.MediumPurple,
        ];

        var idx = 0;
        foreach (var series in _vm.IndexSeries)
        {
            var values = series.Sparkline30d.TakeLast(_vm.RangeDays).ToArray();
            if (values.Length == 0)
            {
                idx++;
                continue;
            }

            var xs = Enumerable.Range(0, values.Length).Select(static i => (double)i).ToArray();
            var line = MerIndexPlot.Plot.Add.Scatter(xs, values);
            line.LegendText = series.Name;
            var isSelected = string.Equals(series.Code, _vm.SelectedIndexCode, StringComparison.Ordinal);
            line.Color = palette[idx % palette.Length];
            line.LineWidth = isSelected ? 3.0f : 1.5f;

            if (isSelected && _vm.ShowMovingAverage7 && values.Length >= 7)
            {
                var ma7 = new double[values.Length];
                for (var i = 0; i < values.Length; i++)
                {
                    var start = Math.Max(0, i - 6);
                    ma7[i] = values[start..(i + 1)].Average();
                }

                var maLine = MerIndexPlot.Plot.Add.Scatter(xs, ma7);
                maLine.LegendText = $"{series.Name} MA7";
                maLine.Color = Colors.WhiteSmoke;
                maLine.LinePattern = LinePattern.Dashed;
                maLine.LineWidth = 1.5f;
            }

            idx++;
        }

        MerIndexPlot.Plot.ShowLegend();
        MerIndexPlot.Plot.Axes.AutoScale();
        MerIndexPlot.Refresh();
    }
}
