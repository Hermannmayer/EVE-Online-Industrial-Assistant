using System.Globalization;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Data.Converters;
using Avalonia.Media;

namespace Eve.Desktop.Views.Shell;

/// <summary>Converts an SVG path string into a <see cref="StreamGeometry"/>.</summary>
public sealed class NavIconGeometryConverter : IValueConverter
{
    public static readonly NavIconGeometryConverter Instance = new();

    public object? Convert(object? value, Type targetType, object? parameter, CultureInfo culture)
        => value is string s && !string.IsNullOrWhiteSpace(s) ? StreamGeometry.Parse(s) : null;

    public object? ConvertBack(object? value, Type targetType, object? parameter, CultureInfo culture)
        => throw new NotSupportedException();
}

/// <summary>Resolves a theme brush resource key (e.g. EvePrimary) into an <see cref="IBrush"/>.</summary>
public sealed class NavIconBrushConverter : IValueConverter
{
    public static readonly NavIconBrushConverter Instance = new();

    public object? Convert(object? value, Type targetType, object? parameter, CultureInfo culture)
    {
        if (value is string key && !string.IsNullOrWhiteSpace(key)
            && Avalonia.Application.Current is { } app
            && app.TryGetResource(key, app.ActualThemeVariant, out var res)
            && res is IBrush brush)
        {
            return brush;
        }

        return Brushes.SteelBlue;
    }

    public object? ConvertBack(object? value, Type targetType, object? parameter, CultureInfo culture)
        => throw new NotSupportedException();
}

/// <summary>主窗口左侧 160px 导航栏（7 项主导航 + 底部 3 按钮）。</summary>
public partial class ShellNavPanel : UserControl
{
    /// <summary>点击底部「机库」按钮时触发。</summary>
    public event EventHandler? HangarClicked;

    /// <summary>点击底部「人物」按钮时触发。</summary>
    public event EventHandler? CharacterClicked;

    /// <summary>点击底部「系统」按钮时触发。</summary>
    public event EventHandler? SystemClicked;

    /// <summary>创建左侧导航栏。</summary>
    public ShellNavPanel()
    {
        InitializeComponent();

        HangarButton.Click += (_, _) => HangarClicked?.Invoke(this, EventArgs.Empty);
        CharacterButton.Click += (_, _) => CharacterClicked?.Invoke(this, EventArgs.Empty);
        SystemButton.Click += (_, _) => SystemClicked?.Invoke(this, EventArgs.Empty);
    }
}
