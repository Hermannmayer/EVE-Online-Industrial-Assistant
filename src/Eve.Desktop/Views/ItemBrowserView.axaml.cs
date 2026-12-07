using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Items;

namespace Eve.Desktop.Views;

/// <summary>物品查询页视图。</summary>
public partial class ItemBrowserView : UserControl
{
    /// <summary>创建视图。</summary>
    public ItemBrowserView() => AvaloniaXamlLoader.Load(this);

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
