using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>资产页视图。</summary>
public partial class AssetView : UserControl
{
    /// <summary>创建视图。</summary>
    public AssetView()
    {
        AvaloniaXamlLoader.Load(this);

        // 首次显示时才查库。**没有这个钩子页面就是空白的** ——
        // ViewModel 的构造函数刻意不再调 Reload()（否则启动要串行跑完所有页面），
        // 加载时机改由这里触发。漏挂的表现是「页面打开后一行数据都没有」，
        // 编译、单测都不会报错。
        AttachedToVisualTree += (_, _) =>
            (DataContext as Eve.Presentation.Assets.AssetViewModel)?.EnsureLoaded();
    }
}
