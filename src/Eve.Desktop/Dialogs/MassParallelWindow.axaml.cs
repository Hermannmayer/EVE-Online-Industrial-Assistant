using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>批量调整并行数弹窗。</summary>
public partial class MassParallelWindow : Window
{
    public MassParallelWindow() => InitializeComponent();

    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is MassParallelViewModel vm)
        {
            vm.RequestClose = r => Close(r);
        }
    }
}
