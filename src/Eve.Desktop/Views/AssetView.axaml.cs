using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>资产页视图。</summary>
public partial class AssetView : UserControl
{
    /// <summary>创建视图。</summary>
    public AssetView() => AvaloniaXamlLoader.Load(this);
}
