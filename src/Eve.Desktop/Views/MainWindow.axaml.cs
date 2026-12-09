using Avalonia;
using Avalonia.Controls;

namespace Eve.Desktop.Views;

/// <summary>主窗口。</summary>
public partial class MainWindow : Window
{
    /// <summary>创建窗口。</summary>
    public MainWindow()
    {
        InitializeComponent();

        Opened += (_, _) => FitToScreen();

    }

    /// <summary>按**相对比例**让窗口适配当前屏幕。</summary>
    /// <remarks>
    /// <para>
    /// **不写死像素**。理由（用户指出）：这台机器是 4K + 1.5x 缩放，
    /// 但别人可能是 1080p、2K、或 4K 无缩放 —— 写死 1180×760 在小屏上会超出、
    /// 在大屏上又显得局促。按屏幕的百分比算才通用。
    /// </para>
    /// <para>
    /// **单位必须统一**：<see cref="Window.Width"/> 是逻辑像素，
    /// <c>Screen.WorkingArea</c> 也是逻辑像素，两者可以直接比较。
    /// 但 <c>GetWindowRect</c> 给的是**物理**像素，混用会算出完全错误的结果
    /// （我在这上面误判过一轮：以为窗口越界，其实它在 3840 的物理坐标里只占 73%）。
    /// </para>
    /// <para>
    /// 比例取值：宽 62%、高 78%，并夹在 [最小尺寸, 屏幕可用区] 之间。
    /// 62% 的来源：1180 / 1900 ≈ 0.62，是原设计在 1080p 逻辑宽度下的观感。
    /// </para>
    /// </remarks>
    private void FitToScreen()
    {
        var screen = Screens.ScreenFromWindow(this) ?? Screens.Primary;
        if (screen is null)
        {
            return;
        }

        // WorkingArea 与 Width/Height 同为逻辑像素，可直接比较。
        var area = screen.WorkingArea;
        var scale = screen.Scaling <= 0 ? 1.0 : screen.Scaling;

        // WorkingArea 是物理像素，换算成逻辑像素后再参与计算。
        var logicalWidth = area.Width / scale;
        var logicalHeight = area.Height / scale;

        var targetWidth = Math.Clamp(logicalWidth * 0.62, MinWidth, logicalWidth);
        var targetHeight = Math.Clamp(logicalHeight * 0.78, MinHeight, logicalHeight);

        Width = Math.Round(targetWidth);
        Height = Math.Round(targetHeight);

        // 尺寸变了之后重新居中：用比例算，不依赖具体坐标。
        Position = new PixelPoint(
            area.X + (int)Math.Round((area.Width - (Width * scale)) / 2),
            area.Y + (int)Math.Round((area.Height - (Height * scale)) / 2));
    }
}

