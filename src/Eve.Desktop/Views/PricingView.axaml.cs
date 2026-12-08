using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>估价页视图。</summary>
public partial class PricingView : UserControl
{
    /// <summary>创建视图。</summary>
    public PricingView() => AvaloniaXamlLoader.Load(this);
}
