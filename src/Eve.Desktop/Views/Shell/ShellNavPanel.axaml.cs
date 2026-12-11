using Avalonia.Controls;

namespace Eve.Desktop.Views.Shell;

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
