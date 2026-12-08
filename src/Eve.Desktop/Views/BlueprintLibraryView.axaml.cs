using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>蓝图库页视图（v1 的 14 列 + 机库来源列）。</summary>
public partial class BlueprintLibraryView : UserControl
{
    /// <summary>创建视图。</summary>
    public BlueprintLibraryView()
    {
        AvaloniaXamlLoader.Load(this);

        // 首次显示时才查库：构造期查库会让启动串行跑完所有页面。
        AttachedToVisualTree += (_, _) =>
            (DataContext as Eve.Presentation.Blueprints.BlueprintLibraryViewModel)?.EnsureLoaded();

        // 双击复制单元格 / Ctrl+C 复制选中行（多选时按行拼成列）。
        // 放在 Load 之后，此时 Grid 已由 XAML 解析出来。
        Interaction.GridClipboard.Attach(this.FindControl<Avalonia.Controls.DataGrid>("Grid")!);
    }
}
