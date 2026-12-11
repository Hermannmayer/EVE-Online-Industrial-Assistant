using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>发明结果回填弹窗。</summary>
public partial class InventionOutcomeListWindow : Window
{
    public InventionOutcomeListWindow() => InitializeComponent();

    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is InventionOutcomeListViewModel vm)
        {
            vm.RequestClose = r => Close(r);
        }
    }
}
