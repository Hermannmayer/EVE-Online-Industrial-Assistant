using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>部分启动弹窗。</summary>
public partial class PartialStartWindow : Window
{
    public PartialStartWindow() => InitializeComponent();

    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is PartialStartViewModel vm)
        {
            vm.RequestClose = r => Close(r);
        }
    }
}
