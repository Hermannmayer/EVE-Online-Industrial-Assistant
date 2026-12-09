using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Pulse;
using ScottPlot.Avalonia;

namespace Eve.Desktop.Views;

/// <summary>Market pulse page: price history chart plus analyzer verdict.</summary>
public partial class PulseView : UserControl
{
    private PulseViewModel? _viewModel;

    /// <summary>Create the page.</summary>
    public PulseView()
    {
        AvaloniaXamlLoader.Load(this);
        DataContextChanged += OnDataContextChanged;
    }

    private void OnDataContextChanged(object? sender, System.EventArgs e)
    {
        _viewModel = DataContext as PulseViewModel;
        if (_viewModel is null)
        {
            return;
        }

        _viewModel.EnsureLoaded();
        _viewModel.Points.CollectionChanged += (_, _) => Draw();
        Draw();
    }

    /// <summary>Redraw the price line.</summary>
    /// <remarks>
    /// Days without a price are skipped rather than plotted as zero: a zero would read
    /// as "the item became free", which is a very different conclusion from "no data".
    /// </remarks>
    private void Draw()
    {
        var plot = this.FindControl<AvaPlot>("Plot");
        if (plot is null || _viewModel is null)
        {
            return;
        }

        plot.Plot.Clear();

        var priced = _viewModel.Points
            .Where(p => p.Price is > 0)
            .ToList();

        if (priced.Count >= 2)
        {
            var xs = priced.Select(p => (double)p.Day).ToArray();
            var ys = priced.Select(p => p.Price!.Value).ToArray();
            plot.Plot.Add.Scatter(xs, ys);
        }

        plot.Plot.Axes.AutoScale();
        plot.Refresh();
    }
}