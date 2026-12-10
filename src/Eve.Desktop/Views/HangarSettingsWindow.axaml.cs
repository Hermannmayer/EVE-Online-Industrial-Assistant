using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Views;

/// <summary>Hangar facility, tax and rig configuration.</summary>
/// <remarks>
/// Stays open after saving unless everything succeeded: a partial save that closes the window
/// hides which hangar failed, and the user is left with numbers they cannot explain.
/// </remarks>
public partial class HangarSettingsWindow : Window
{
    private readonly HangarSettingsViewModel _viewModel;

    /// <summary>Create the dialog for the XAML loader.</summary>
    public HangarSettingsWindow()
        : this(new HangarSettingsViewModel(null, null, null))
    {
    }

    /// <summary>Create the dialog bound to a model.</summary>
    /// <param name="viewModel">The configuration model.</param>
    public HangarSettingsWindow(HangarSettingsViewModel viewModel)
    {
        ArgumentNullException.ThrowIfNull(viewModel);
        _viewModel = viewModel;

        AvaloniaXamlLoader.Load(this);
        DataContext = viewModel;
        RefreshStatus();

        this.FindControl<Button>("SaveButton")!.Click += (_, _) =>
        {
            var saved = viewModel.Save();
            RefreshStatus();
            if (saved)
            {
                Close(true);
            }
        };

        this.FindControl<Button>("ReloadButton")!.Click += (_, _) =>
        {
            viewModel.Reload();
            RefreshStatus();
        };

        this.FindControl<Button>("CloseButton")!.Click += (_, _) => Close(false);
    }

    private void RefreshStatus() =>
        this.FindControl<TextBlock>("StatusText")!.Text = _viewModel.StatusText;
}
