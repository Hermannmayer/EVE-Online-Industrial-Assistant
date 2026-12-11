using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>挂单变动确认弹窗。</summary>
public partial class OrderChangeDialog : Window
{
    /// <summary>创建弹窗。</summary>
    public OrderChangeDialog()
    {
        InitializeComponent();
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is OrderChangeViewModel vm)
        {
            vm.RequestClose = result => Close(result);
        }
    }
}
