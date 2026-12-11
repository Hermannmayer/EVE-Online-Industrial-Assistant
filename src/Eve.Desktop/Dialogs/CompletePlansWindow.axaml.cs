using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>全部下线确认弹窗。</summary>
public partial class CompletePlansWindow : Window
{
    public CompletePlansWindow() => InitializeComponent();

    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is CompletePlansViewModel vm)
        {
            vm.RequestClose = r => Close(r);
        }
    }
}
