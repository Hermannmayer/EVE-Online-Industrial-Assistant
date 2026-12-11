using Avalonia.Controls;
using Eve.Presentation.Pages;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 7：仓库管理视图（共享机库选择 + 库存 10 列 + 蓝图 14 列 + 多选）。</summary>
public partial class StoragePageView : UserControl
{
    /// <summary>创建仓库管理视图。</summary>
    public StoragePageView()
    {
        InitializeComponent();

        AttachedToVisualTree += async (_, _) =>
        {
            if (DataContext is StoragePageViewModel vm)
            {
                await vm.EnsureLoadedAsync().ConfigureAwait(true);
            }
        };
    }
}
