using Avalonia.Controls;
using Eve.Presentation.Pages;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 5：市场监控视图（大盘 8 区 + BOM 传导抽屉 + 关注物品）。</summary>
public partial class MarketMonitorPageView : UserControl
{
    /// <summary>创建市场监控视图。</summary>
    public MarketMonitorPageView()
    {
        InitializeComponent();

        AttachedToVisualTree += async (_, _) =>
        {
            if (DataContext is MarketMonitorPageViewModel vm)
            {
                await vm.RefreshIndicesAsync().ConfigureAwait(true);
            }
        };
    }
}
