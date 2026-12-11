using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>Modal window for <see cref="BomBreakdownViewModel"/>.</summary>
public partial class BomBreakdownWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="BomBreakdownWindow"/>.</summary>
    public BomBreakdownWindow()
    {
        InitializeComponent();
        Opened += async (_, _) =>
        {
            if (DataContext is BomBreakdownViewModel vm)
            {
                await vm.LoadAsync().ConfigureAwait(true);
            }
        };
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is BomBreakdownViewModel vm)
        {
            vm.RequestClose = result => Close(result);
        }
    }
}
