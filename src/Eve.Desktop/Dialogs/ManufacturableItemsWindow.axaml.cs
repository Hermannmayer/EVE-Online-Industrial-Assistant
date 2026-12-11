using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Input.Platform;
using Eve.Desktop.Platform;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>非模态单例可制造物品浏览器窗口。</summary>
public partial class ManufacturableItemsWindow : Window
{
    private ManufacturableItemsViewModel? _vm;

    public ManufacturableItemsWindow()
    {
        InitializeComponent();
        PinCheckBox.IsCheckedChanged += (_, _) => WindowPinHelper.ApplyPin(this, PinCheckBox.IsChecked == true);
        KeyDown += (_, e) =>
        {
            if (e.Key == Key.C && e.KeyModifiers.HasFlag(KeyModifiers.Control) && _vm is not null)
            {
                _vm.CopySelectedRowCommand.Execute(null);
                e.Handled = true;
            }
        };
    }

    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.CopyRequested -= OnCopyRequested;
        }

        _vm = DataContext as ManufacturableItemsViewModel;
        if (_vm is not null)
        {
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
