using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>蓝图库页视图（v1 的 14 列 + 机库来源列）。</summary>
public partial class BlueprintLibraryView : UserControl
{
    /// <summary>创建视图。</summary>
    public BlueprintLibraryView() => AvaloniaXamlLoader.Load(this);
}
