using Avalonia.Controls;
using Eve.Desktop.Platform;

namespace Eve.Desktop.Views.Shell;

/// <summary>主窗口顶部标题行（32px）与全局工具行（36px）。</summary>
public partial class ShellTitleBar : UserControl
{
    public ShellTitleBar()
    {
        InitializeComponent();

        Win32TitleBarDragHelper.Attach(DragSurface, () => TopLevel.GetTopLevel(this) as Window);

        MinimizeButton.Click += (_, _) =>
        {
            if (TopLevel.GetTopLevel(this) is Window window)
            {
                window.WindowState = WindowState.Minimized;
            }
        };

        MaximizeButton.Click += (_, _) =>
        {
            if (TopLevel.GetTopLevel(this) is Window window)
            {
                window.WindowState = window.WindowState == WindowState.Maximized
                    ? WindowState.Normal
                    : WindowState.Maximized;
            }
        };

        CloseButton.Click += (_, _) =>
        {
            if (TopLevel.GetTopLevel(this) is Window window)
            {
                window.Close();
            }
        };
    }
}
