using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>库存页视图（v1 的 10 列 + 机库来源列）。</summary>
public partial class InventoryView : UserControl
{
    /// <summary>创建视图。</summary>
    public InventoryView() => AvaloniaXamlLoader.Load(this);
}
