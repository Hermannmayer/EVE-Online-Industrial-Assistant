using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Items;

namespace Eve.Desktop.Views;

/// <summary>物品查询页视图。</summary>
public partial class ItemBrowserView : UserControl
{
    /// <summary>创建视图。</summary>
    public ItemBrowserView()
    {
        AvaloniaXamlLoader.Load(this);

        // 首次显示时才查库：构造期查库会让启动串行跑完所有页面。
        AttachedToVisualTree += (_, _) =>
        {
            var viewModel = DataContext as Eve.Presentation.Items.ItemBrowserViewModel;
            viewModel?.EnsureLoaded();
            viewModel?.ReloadCapacities();
        };

        // 双击复制单元格 / Ctrl+C 复制选中行（多选时按行拼成列）。
        // 放在 Load 之后，此时 Grid 已由 XAML 解析出来。
        Interaction.GridClipboard.Attach(this.FindControl<Avalonia.Controls.DataGrid>("Grid")!);
    }

    /// <summary>搜索框回车即搜索。</summary>
    /// <param name="sender">事件源。</param>
    /// <param name="e">按键参数。</param>
    /// <remarks>副作用：触发一次查询。</remarks>
    private void OnSearchKeyDown(object? sender, KeyEventArgs e)
    {
        if (e.Key != Key.Enter || DataContext is not ItemBrowserViewModel viewModel)
        {
            return;
        }

        viewModel.Reload();
        e.Handled = true;
    }
}
