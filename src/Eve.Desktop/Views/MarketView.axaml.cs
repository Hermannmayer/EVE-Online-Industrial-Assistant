using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>市场贸易页视图。</summary>
public partial class MarketView : UserControl
{
    /// <summary>创建视图。</summary>
    public MarketView() => AvaloniaXamlLoader.Load(this);
}
