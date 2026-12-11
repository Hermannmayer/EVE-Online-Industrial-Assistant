using Avalonia.Controls;
using Eve.Desktop.Dialogs;
using Eve.Presentation.Pages;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 4：市场贸易视图（170px 分类树 + 12 列套利表 + 置顶购物车浮窗）。</summary>
public partial class TradePageView : UserControl
{
    private TradeCartWindow? _cartWindow;

    /// <summary>创建市场贸易视图。</summary>
    public TradePageView()
    {
        InitializeComponent();

        CartButton.Click += (_, _) =>
        {
            if (DataContext is not TradePageViewModel vm)
            {
                return;
            }

            if (_cartWindow is not null && _cartWindow.IsVisible)
            {
                _cartWindow.Activate();
                return;
            }

            _cartWindow = new TradeCartWindow { DataContext = vm.Cart };
            _cartWindow.Closed += (_, _) => _cartWindow = null;

            if (TopLevel.GetTopLevel(this) is Window owner)
            {
                _cartWindow.Show(owner);
            }
            else
            {
                _cartWindow.Show();
            }
        };
    }
}
