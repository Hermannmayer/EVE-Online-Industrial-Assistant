using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>批量设置成本价弹窗。</summary>
public partial class BatchCostPriceDialog : Window
{
    public BatchCostPriceDialog() => InitializeComponent();

    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is BatchCostPriceViewModel vm)
        {
            vm.RequestClose = r => Close(r);
        }
    }
}
