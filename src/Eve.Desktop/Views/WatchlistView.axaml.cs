using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Watchlist;

namespace Eve.Desktop.Views;

/// <summary>市场监控页。</summary>
public partial class WatchlistView : UserControl
{
    /// <summary>创建页面。</summary>
    public WatchlistView()
    {
        AvaloniaXamlLoader.Load(this);
        DataContextChanged += OnDataContextChanged;
    }

    /// <summary>首次拿到 ViewModel 时加载数据。</summary>
    /// <param name="sender">事件源。</param>
    /// <param name="e">事件参数。</param>
    /// <remarks>
    /// **漏了这一步页面就是空白的** —— 构造期不再查库（否则启动要串行跑完所有页面），
    /// 加载时机移到这里。这个坑在另外三个页面上都踩过。
    /// </remarks>
    private void OnDataContextChanged(object? sender, System.EventArgs e)
    {
        if (DataContext is WatchlistViewModel viewModel)
        {
            viewModel.EnsureLoaded();
        }
    }
}

