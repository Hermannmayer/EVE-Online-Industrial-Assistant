using System.Runtime.InteropServices;
using Avalonia;
using Avalonia.Controls;

namespace Eve.Desktop.Platform;

/// <summary>全应用窗口置顶与重申工具（会话态，永不落盘）。</summary>
public static class WindowPinHelper
{
    private static readonly IntPtr HwndTopmost = new(-1);
    private static readonly IntPtr HwndNoTopmost = new(-2);
    private const uint SwpNoSize = 0x0001;
    private const uint SwpNoMove = 0x0002;
    private const uint SwpNoActivate = 0x0010;
    private const int GwlExStyle = -20;
    private const nint WsExTopmost = 0x00000008;

    private static readonly HashSet<Window> Reasserting = [];

    /// <summary>设置窗口置顶状态（Windows 走 SetWindowPos，非 Windows 回退 Avalonia Topmost）。</summary>
    public static void ApplyPin(Window window, bool isPinned)
    {
        ArgumentNullException.ThrowIfNull(window);

        if (!Reasserting.Add(window))
        {
            return;
        }

        try
        {
            window.Topmost = isPinned;

            if (OperatingSystem.IsWindows())
            {
                var hwnd = window.TryGetPlatformHandle()?.Handle ?? IntPtr.Zero;
                if (hwnd != IntPtr.Zero)
                {
                    SetWindowPos(
                        hwnd,
                        isPinned ? HwndTopmost : HwndNoTopmost,
                        0, 0, 0, 0,
                        SwpNoMove | SwpNoSize | SwpNoActivate);
                }
            }
        }
        finally
        {
            Reasserting.Remove(window);
        }
    }

    /// <summary>在 Opened / Activated / 显示后重申置顶，抵消 Activate() 将窗口降回 HWND_TOP 的问题。</summary>
    public static void AttachPinReassertion(Window window, Func<bool> isPinnedSelector)
    {
        ArgumentNullException.ThrowIfNull(window);
        ArgumentNullException.ThrowIfNull(isPinnedSelector);

        void Reassert()
        {
            if (isPinnedSelector())
            {
                ApplyPin(window, true);
            }
        }

        window.Opened += (_, _) => Reassert();
        window.Activated += (_, _) => Reassert();
        window.PropertyChanged += (_, args) =>
        {
            if (args.Property == Visual.IsVisibleProperty && window.IsVisible)
            {
                Reassert();
            }
        };
    }

    /// <summary>检查属主窗口当前是否处于置顶态（用于模态框防死锁继承）。</summary>
    public static bool IsWindowTopmost(Window? window)
    {
        if (window is null)
        {
            return false;
        }

        if (window.Topmost)
        {
            return true;
        }

        if (OperatingSystem.IsWindows())
        {
            var hwnd = window.TryGetPlatformHandle()?.Handle ?? IntPtr.Zero;
            if (hwnd != IntPtr.Zero)
            {
                var exStyle = GetWindowLongPtr(hwnd, GwlExStyle);
                return (exStyle & WsExTopmost) != 0;
            }
        }

        return false;
    }

    [DllImport("user32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetWindowPos(
        IntPtr hWnd,
        IntPtr hWndInsertAfter,
        int x,
        int y,
        int cx,
        int cy,
        uint uFlags);

    [DllImport("user32.dll", EntryPoint = "GetWindowLongPtrW", SetLastError = true)]
    private static extern nint GetWindowLongPtr(IntPtr hWnd, int nIndex);
}
