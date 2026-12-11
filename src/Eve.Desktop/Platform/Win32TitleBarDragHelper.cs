using System.Runtime.InteropServices;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;

namespace Eve.Desktop.Platform;

/// <summary>无边框标题栏原生拖拽与 Windows Aero Snap 辅助。</summary>
public static class Win32TitleBarDragHelper
{
    private const int SmCxDrag = 68;
    private const int SmCyDrag = 69;
    private const uint WmNcLButtonDown = 0x00A1;
    private static readonly IntPtr HtCaption = new(2);

    /// <summary>将原生拖拽、阈值判定、最大化按比例还原及双击最大化/还原绑定到标题栏控件。</summary>
    public static void Attach(Control dragSurface, Func<Window?> windowResolver)
    {
        ArgumentNullException.ThrowIfNull(dragSurface);
        ArgumentNullException.ThrowIfNull(windowResolver);

        var pressed = false;
        var startPoint = default(Point);
        PointerPressedEventArgs? pressedArgs = null;

        dragSurface.PointerPressed += (_, e) =>
        {
            if (!e.GetCurrentPoint(dragSurface).Properties.IsLeftButtonPressed)
            {
                return;
            }

            var window = windowResolver();
            if (window is null)
            {
                return;
            }

            if (e.ClickCount >= 2)
            {
                pressed = false;
                pressedArgs = null;
                window.WindowState = window.WindowState == WindowState.Maximized
                    ? WindowState.Normal
                    : WindowState.Maximized;
                e.Handled = true;
                return;
            }

            pressed = true;
            pressedArgs = e;
            startPoint = e.GetPosition(window);
        };

        dragSurface.PointerMoved += (_, e) =>
        {
            if (!pressed)
            {
                return;
            }

            if (!e.GetCurrentPoint(dragSurface).Properties.IsLeftButtonPressed)
            {
                pressed = false;
                return;
            }

            var window = windowResolver();
            if (window is null)
            {
                pressed = false;
                return;
            }

            var current = e.GetPosition(window);
            var (dxThreshold, dyThreshold) = GetDragThreshold();
            if (Math.Abs(current.X - startPoint.X) < dxThreshold
                && Math.Abs(current.Y - startPoint.Y) < dyThreshold)
            {
                return;
            }

            pressed = false;

            if (window.WindowState == WindowState.Maximized)
            {
                var ratio = Math.Clamp(current.X / Math.Max(1.0, window.Bounds.Width), 0.1, 0.9);
                var screenPos = window.PointToScreen(current);
                window.WindowState = WindowState.Normal;
                var scale = window.DesktopScaling <= 0 ? 1.0 : window.DesktopScaling;
                var restoredWidthPx = window.Width * scale;
                window.Position = new PixelPoint(
                    (int)Math.Round(screenPos.X - restoredWidthPx * ratio),
                    Math.Max(0, screenPos.Y - (int)Math.Round(16 * scale)));
            }

            if (OperatingSystem.IsWindows())
            {
                var hwnd = window.TryGetPlatformHandle()?.Handle ?? IntPtr.Zero;
                if (hwnd != IntPtr.Zero)
                {
                    ReleaseCapture();
                    PostMessage(hwnd, WmNcLButtonDown, HtCaption, IntPtr.Zero);
                    return;
                }
            }

            if (pressedArgs is not null)
            {
                window.BeginMoveDrag(pressedArgs);
                pressedArgs = null;
            }
        };

        dragSurface.PointerReleased += (_, _) => { pressed = false; pressedArgs = null; };
        dragSurface.PointerCaptureLost += (_, _) => { pressed = false; pressedArgs = null; };
    }

    private static (double Dx, double Dy) GetDragThreshold()
    {
        if (OperatingSystem.IsWindows())
        {
            return (Math.Max(4, GetSystemMetrics(SmCxDrag)), Math.Max(4, GetSystemMetrics(SmCyDrag)));
        }

        return (4, 4);
    }

    [DllImport("user32.dll")]
    private static extern int GetSystemMetrics(int nIndex);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool ReleaseCapture();

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool PostMessage(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);
}
