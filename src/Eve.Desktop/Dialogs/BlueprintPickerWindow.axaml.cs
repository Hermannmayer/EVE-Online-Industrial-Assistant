using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>绑定蓝图弹窗。</summary>
public partial class BlueprintPickerWindow : Window
{
    public BlueprintPickerWindow() => InitializeComponent();

    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is BlueprintPickerViewModel vm)
        {
            vm.RequestClose = r => Close(r);
        }
    }
}
