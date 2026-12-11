using Avalonia.Controls;

namespace Eve.Desktop.Views.Shell;

/// <summary>主窗口底部 26px 状态栏（数据库灯 + ESI 角色数 + 价格时间 + 后台进度）。</summary>
public partial class ShellStatusBar : UserControl
{
    /// <summary>创建状态栏控件。</summary>
    public ShellStatusBar()
    {
        InitializeComponent();
    }
}
