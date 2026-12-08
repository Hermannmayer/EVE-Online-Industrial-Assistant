using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Shapes;
using Avalonia.Layout;
using Avalonia.Markup.Xaml;
using Avalonia.Media;
using Eve.Presentation.Plans;

namespace Eve.Desktop.Views;

/// <summary>Production gantt page.</summary>
/// <remarks>
/// <para>
/// The bars are drawn imperatively into a Canvas instead of an ItemsControl.
/// Both a Grid-based and a Canvas-based DataTemplate failed to render anything --
/// not even a debug background -- so the item template was never instantiated.
/// Drawing children directly sidesteps the template mechanism entirely and is
/// straightforward to reason about: every bar is one Rectangle at a known offset.
/// </para>
/// <para>
/// Coordinates come from <see cref="GanttBarViewModel.BarOffset"/> and
/// <see cref="GanttBarViewModel.BarWidth"/>, which already convert hours to pixels.
/// </para>
/// </remarks>
public partial class GanttView : UserControl
{
    private const double LabelWidth = 200;
    private const double RowHeight = 32;
    private const double BarHeight = 18;
    private const double TrailingWidth = 200;

    private static readonly string[] Palette =
    [
        "EveAccentPrimary", "EveAccentGreen", "EveAccentOrange",
        "EveAccentCyan", "EveAccentRed", "EveAccentPurple",
    ];

    private GanttViewModel? _viewModel;

    /// <summary>Create the page.</summary>
    public GanttView()
    {
        AvaloniaXamlLoader.Load(this);
        DataContextChanged += OnDataContextChanged;
    }

    private void OnDataContextChanged(object? sender, System.EventArgs e)
    {
        _viewModel = DataContext as GanttViewModel;
        if (_viewModel is null)
        {
            return;
        }

        // EnsureLoaded is idempotent; calling it here is what actually triggers the query.
        _viewModel.EnsureLoaded();
        _viewModel.Bars.CollectionChanged += (_, _) => Draw();
        Draw();
    }

    /// <summary>(Re)draw every bar.</summary>
    /// <remarks>
    /// Reads the bars off the view model and rebuilds the canvas children.
    /// Clearing first keeps repeated refreshes from stacking duplicate rectangles.
    /// </remarks>
    private void Draw()
    {
        var canvas = this.FindControl<Canvas>("BarCanvas");
        if (canvas is null || _viewModel is null)
        {
            return;
        }

        canvas.Children.Clear();

        var rows = _viewModel.Bars;
        if (rows.Count == 0)
        {
            return;
        }

        var axisWidth = _viewModel.MaxHours * 12;
        canvas.Width = LabelWidth + axisWidth + TrailingWidth;
        canvas.Height = Math.Max(rows.Count * RowHeight + 8, 100);

        for (var i = 0; i < rows.Count; i++)
        {
            var row = rows[i];
            var top = i * RowHeight + 7;

            // Label
            var label = new TextBlock
            {
                Text = row.Name,
                FontSize = 12,
                Width = LabelWidth - 16,
                TextTrimming = TextTrimming.CharacterEllipsis,
            };
            label.Bind(ForegroundProperty, this.GetResourceObservable("EveTextPrimary"));
            Canvas.SetLeft(label, 8);
            Canvas.SetTop(label, top + 2);
            canvas.Children.Add(label);

            // Bar
            var bar = new Rectangle
            {
                Width = row.BarWidth,
                Height = BarHeight,
                RadiusX = 3,
                RadiusY = 3,
            };
            bar.Bind(Shape.FillProperty, this.GetResourceObservable(Palette[i % Palette.Length]));
            Canvas.SetLeft(bar, LabelWidth + row.BarOffset);
            Canvas.SetTop(bar, top);
            ToolTip.SetTip(bar, row.EndText);
            canvas.Children.Add(bar);

            // End time
            var end = new TextBlock
            {
                Text = row.EndText,
                FontSize = 11,
                Width = TrailingWidth - 16,
                TextAlignment = TextAlignment.Right,
            };
            end.Bind(ForegroundProperty, this.GetResourceObservable("EveTextSecondary"));
            Canvas.SetLeft(end, LabelWidth + axisWidth + 8);
            Canvas.SetTop(end, top + 2);
            canvas.Children.Add(end);
        }
    }
}