using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>工业计划页视图（20 列）。</summary>
public partial class PlanTableView : UserControl
{
    /// <summary>创建视图。</summary>
    public PlanTableView()
    {
        AvaloniaXamlLoader.Load(this);

        // 双击复制单元格 / Ctrl+C 复制选中行（多选时按行拼成列）。
        // 放在 Load 之后，此时 Grid 已由 XAML 解析出来。
        Interaction.GridClipboard.Attach(this.FindControl<Avalonia.Controls.DataGrid>("Grid")!);
    }
}
