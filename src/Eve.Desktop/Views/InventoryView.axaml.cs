using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>库存页视图（v1 的 10 列 + 机库来源列）。</summary>
public partial class InventoryView : UserControl
{
    /// <summary>创建视图。</summary>
    public InventoryView()
    {
        AvaloniaXamlLoader.Load(this);

        // 双击复制单元格 / Ctrl+C 复制选中行（多选时按行拼成列）。
        // 放在 Load 之后，此时 Grid 已由 XAML 解析出来。
        Interaction.GridClipboard.Attach(this.FindControl<Avalonia.Controls.DataGrid>("Grid")!);

        // 首次显示时才查库，理由见 AssetView 的同名钩子。
        AttachedToVisualTree += (_, _) =>
            (DataContext as Eve.Presentation.Inventory.InventoryViewModel)?.EnsureLoaded();
    }
}
