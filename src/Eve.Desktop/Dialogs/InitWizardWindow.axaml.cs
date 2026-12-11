using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>10 步 DAG 数据初始化向导窗口。</summary>
public partial class InitWizardWindow : Window
{
    private InitWizardViewModel? _hookedVm;

    public InitWizardWindow()
    {
        InitializeComponent();
        DataContextChanged += OnDataContextChanged;
    }

    private void OnDataContextChanged(object? sender, EventArgs e)
    {
        if (_hookedVm is not null)
        {
            _hookedVm.CloseRequested -= OnCloseRequested;
            _hookedVm = null;
        }

        if (DataContext is InitWizardViewModel vm)
        {
            _hookedVm = vm;
            vm.CloseRequested += OnCloseRequested;
        }
    }

    private void OnCloseRequested(bool ok) => Close(ok);
}
