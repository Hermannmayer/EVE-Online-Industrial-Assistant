using System.Collections;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Media;
using Eve.Presentation.Plans;

namespace Eve.Desktop.Views.Pages.Industry;

/// <summary>Custom-drawn Gantt chart control supporting horizontal zoom and click selection.</summary>
public sealed class FGanttChartControl : Control
{
    /// <summary>Plans rendered as horizontal bars.</summary>
    public static readonly StyledProperty<IEnumerable?> ItemsSourceProperty =
        AvaloniaProperty.Register<FGanttChartControl, IEnumerable?>(nameof(ItemsSource));

    /// <summary>Horizontal zoom factor.</summary>
    public static readonly StyledProperty<double> ZoomScaleProperty =
        AvaloniaProperty.Register<FGanttChartControl, double>(nameof(ZoomScale), 1.0);

    /// <summary>Pixels per hour bound from the zoom slider (10-80).</summary>
    public static readonly StyledProperty<double> PixelsPerHourProperty =
        AvaloniaProperty.Register<FGanttChartControl, double>(nameof(PixelsPerHour), 12.0);

    /// <summary>Currently selected plan ID.</summary>
    public static readonly StyledProperty<long> SelectedPlanIdProperty =
        AvaloniaProperty.Register<FGanttChartControl, long>(nameof(SelectedPlanId));

    private readonly List<(Rect Bounds, long PlanId)> _hitRects = [];

    static FGanttChartControl()
    {
        AffectsRender<FGanttChartControl>(ItemsSourceProperty, ZoomScaleProperty, PixelsPerHourProperty, SelectedPlanIdProperty);
    }

    /// <summary>Raised when the user clicks a plan bar.</summary>
    public event EventHandler<long>? PlanSelected;

    /// <summary>Plans rendered as horizontal bars.</summary>
    public IEnumerable? ItemsSource
    {
        get => GetValue(ItemsSourceProperty);
        set => SetValue(ItemsSourceProperty, value);
    }

    /// <summary>Horizontal zoom factor.</summary>
    public double ZoomScale
    {
        get => GetValue(ZoomScaleProperty);
        set => SetValue(ZoomScaleProperty, Math.Clamp(value, 0.5, 4.0));
    }

    /// <summary>Pixels per hour (10-80).</summary>
    public double PixelsPerHour
    {
        get => GetValue(PixelsPerHourProperty);
        set => SetValue(PixelsPerHourProperty, Math.Clamp(value, 10.0, 80.0));
    }

    /// <summary>Currently selected plan ID.</summary>
    public long SelectedPlanId
    {
        get => GetValue(SelectedPlanIdProperty);
        set => SetValue(SelectedPlanIdProperty, value);
    }

    /// <inheritdoc />
    protected override void OnPointerWheelChanged(PointerWheelEventArgs e)
    {
        base.OnPointerWheelChanged(e);
        if (e.KeyModifiers.HasFlag(KeyModifiers.Control))
        {
            ZoomScale += e.Delta.Y > 0 ? 0.15 : -0.15;
            e.Handled = true;
        }
    }

    /// <inheritdoc />
    protected override void OnPointerPressed(PointerPressedEventArgs e)
    {
        base.OnPointerPressed(e);
        var pt = e.GetPosition(this);
        foreach (var (bounds, planId) in _hitRects)
        {
            if (bounds.Contains(pt))
            {
                SelectedPlanId = planId;
                PlanSelected?.Invoke(this, planId);
                e.Handled = true;
                break;
            }
        }
    }

    /// <inheritdoc />
    public override void Render(DrawingContext context)
    {
        base.Render(context);
        _hitRects.Clear();

        var width = Bounds.Width;
        var height = Bounds.Height;
        if (width <= 0 || height <= 0)
        {
            return;
        }

        var surfaceBrush = ResolveBrush("EveBgDark", Brushes.Black);
        var borderBrush = ResolveBrush("EveBorder", Brushes.Gray);
        var barBrush = ResolveBrush("EvePrimary", Brushes.SteelBlue);
        var accentBrush = ResolveBrush("EveAccentOrange", Brushes.Orange);
        var textBrush = ResolveBrush("EveTextPrimary", Brushes.White);

        context.FillRectangle(surfaceBrush, new Rect(0, 0, width, height));

        var gridPen = new Pen(borderBrush, 1);
        var effectiveScale = ZoomScale * (PixelsPerHour / 12.0);
        var stepX = Math.Max(48, 90 * effectiveScale);
        for (double x = 160; x < width; x += stepX)
        {
            context.DrawLine(gridPen, new Point(x, 0), new Point(x, height));
        }

        if (ItemsSource is null)
        {
            return;
        }

        var rowIndex = 0;
        const double rowHeight = 28;
        const double labelWidth = 152;
        var typeface = new Typeface(FontFamily.Default);

        foreach (var item in ItemsSource)
        {
            if (item is not PlanRowViewModel row)
            {
                continue;
            }

            var y = 12 + (rowIndex * (rowHeight + 6));
            if (y > height)
            {
                break;
            }

            var label = new FormattedText(
                row.ProductName,
                System.Globalization.CultureInfo.CurrentCulture,
                FlowDirection.LeftToRight,
                typeface,
                12,
                textBrush);
            context.DrawText(label, new Point(8, y + 6));

            var durationHours = Math.Max(1.0, row.TimeValue / 3600.0);
            var barWidth = Math.Clamp(durationHours * 18 * ZoomScale, 28, Math.Max(28, width - labelWidth - 24));
            var barRect = new Rect(labelWidth, y + 3, barWidth, rowHeight - 6);
            var fill = row.Id == SelectedPlanId ? accentBrush : barBrush;
            context.FillRectangle(fill, barRect, 4);
            _hitRects.Add((barRect, row.Id));

            rowIndex++;
        }
    }

    private static IBrush ResolveBrush(string key, IBrush fallback)
    {
        if (Avalonia.Application.Current is not null && Avalonia.Application.Current.TryFindResource(key, out var res) && res is IBrush brush)
        {
            return brush;
        }

        return fallback;
    }
}
