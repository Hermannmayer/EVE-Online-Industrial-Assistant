using Avalonia.Controls;
using Eve.Desktop.Platform;

namespace Eve.Desktop.Dialogs;

/// <summary>独立可置顶贸易购物车浮窗（会话级置顶，默认不置顶）。</summary>
public partial class TradeCartWindow : Window
{
    /// <summary>创建购物车浮窗。</summary>
    public TradeCartWindow()
    {
        InitializeComponent();
        WindowPinHelper.AttachPinReassertion(this, () => PinCheckBox.IsChecked == true);
        PinCheckBox.IsCheckedChanged += (_, _) => WindowPinHelper.ApplyPin(this, PinCheckBox.IsChecked == true);
    }
}
