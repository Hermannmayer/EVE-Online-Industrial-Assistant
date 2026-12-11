using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>Modal window for managing authorized ESI characters and skill sync.</summary>
public partial class CharacterManagerWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="CharacterManagerWindow"/>.</summary>
    public CharacterManagerWindow()
    {
        InitializeComponent();
        Opened += async (_, _) =>
        {
            if (DataContext is CharacterManagerViewModel vm)
            {
                await vm.LoadAsync().ConfigureAwait(true);
            }
        };
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is CharacterManagerViewModel vm)
        {
            vm.RequestClose = result => Close(result);
        }
    }
}
