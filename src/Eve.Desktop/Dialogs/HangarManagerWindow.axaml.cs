using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>Modal window for managing hangars and facility configurations.</summary>
public partial class HangarManagerWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="HangarManagerWindow"/>.</summary>
    public HangarManagerWindow()
    {
        InitializeComponent();
        Opened += async (_, _) =>
        {
            if (DataContext is HangarManagerViewModel vm)
            {
                await vm.LoadAsync().ConfigureAwait(true);
            }
        };
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is HangarManagerViewModel vm)
        {
            vm.RequestClose = result => Close(result);
        }
    }
}
