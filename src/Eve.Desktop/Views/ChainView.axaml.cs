using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>成本传导链页视图。</summary>
public partial class ChainView : UserControl
{
    /// <summary>创建视图。</summary>
    public ChainView() => AvaloniaXamlLoader.Load(this);
}
