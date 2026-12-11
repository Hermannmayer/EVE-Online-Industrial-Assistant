using Avalonia.Controls;
using Eve.Desktop.Dialogs;
using Eve.Desktop.Platform;
using Eve.Presentation.Pages;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 4：市场贸易视图（170px 分类树 + 12 列套利表 + 独立可置顶购物车浮窗）。</summary>
public partial class TradePageView : UserControl
{
    private TradeCartWindow? _cartWindow;

    /// <summary>创建市场贸易视图。</summary>
    public TradePageView()
    {
        InitializeComponent();

        CartButton.Click += (_, _) => OpenCartWindow();
        BottomCartButton.Click += (_, _) => OpenCartWindow();
    }

    private void OpenCartWindow()
    {
        if (DataContext is not TradePageViewModel vm)
        {
            return;
        }

        if (_cartWindow is not null)
        {
            if (!_cartWindow.IsVisible)
            {
                _cartWindow.Show();
            }

            _cartWindow.Activate();
            WindowPinHelper.ApplyPin(_cartWindow, _cartWindow.Topmost);
            return;
        }

        _cartWindow = new TradeCartWindow { DataContext = vm.Cart };
        _cartWindow.Closed += (_, _) => _cartWindow = null;
        _cartWindow.Show();
    }
}
