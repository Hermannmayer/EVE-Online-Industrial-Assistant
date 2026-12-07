using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>设置页视图。</summary>
public partial class SettingsView : UserControl
{
    /// <summary>创建视图。</summary>
    public SettingsView() => AvaloniaXamlLoader.Load(this);
}
