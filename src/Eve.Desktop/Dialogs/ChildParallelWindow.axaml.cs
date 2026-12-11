using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>子计划并行数调整弹窗。</summary>
public partial class ChildParallelWindow : Window
{
    public ChildParallelWindow() => InitializeComponent();

    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is ChildParallelViewModel vm)
        {
            vm.RequestClose = r => Close(r);
        }
    }
}
