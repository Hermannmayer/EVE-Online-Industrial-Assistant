using Avalonia.Controls;
using Avalonia.Input.Platform;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>批量物品对比弹窗。</summary>
public partial class CompareWindow : Window
{
    private CompareViewModel? _vm;

    /// <summary>创建弹窗。</summary>
    public CompareWindow()
    {
        InitializeComponent();
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.CopyRequested -= OnCopyRequested;
        }

        _vm = DataContext as CompareViewModel;
        if (_vm is not null)
        {
            _vm.RequestClose = result => Close(result);
            _vm.CopyRequested += OnCopyRequested;
        }
    }

    private void OnCopyRequested(string text)
    {
        var cb = TopLevel.GetTopLevel(this)?.Clipboard;
        if (cb is not null)
        {
            _ = cb.SetTextAsync(text);
        }
    }
}
