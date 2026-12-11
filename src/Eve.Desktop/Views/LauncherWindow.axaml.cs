using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Desktop.Platform;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Views;

/// <summary>The line launcher.</summary>
/// <remarks>
/// "Start all" stays on the window after a partial failure: the failing plans are named in the
/// status line, and the user decides whether to fix materials or skip them. Closing on the
/// first error would hide the rest.
/// </remarks>
public partial class LauncherWindow : Window
{
    private readonly LauncherViewModel _viewModel;

    /// <summary>Create the dialog for the XAML loader.</summary>
    public LauncherWindow()
        : this(new LauncherViewModel(null, null, null))
    {
    }

    /// <summary>Create the dialog bound to a model.</summary>
    /// <param name="viewModel">The launcher model.</param>
    public LauncherWindow(LauncherViewModel viewModel)
    {
        ArgumentNullException.ThrowIfNull(viewModel);
        _viewModel = viewModel;

        AvaloniaXamlLoader.Load(this);
        DataContext = viewModel;
        this.FindControl<DataGrid>("ResultGrid")!.ItemsSource = viewModel.Rows;
        this.FindControl<ItemsControl>("SkippedHost")!.ItemsSource = viewModel.Skipped;
        var pinBox = this.FindControl<CheckBox>("PinCheckBox")!;
        WindowPinHelper.AttachPinReassertion(this, () => pinBox.IsChecked == true);
        pinBox.IsCheckedChanged += (_, _) => WindowPinHelper.ApplyPin(this, pinBox.IsChecked == true);
        RefreshStatus();

        this.FindControl<Button>("ReloadButton")!.Click += (_, _) =>
        {
            viewModel.Reload();
            RefreshStatus();
        };

        this.FindControl<Button>("CloseButton")!.Click += (_, _) => Close();

        this.FindControl<Button>("StartButton")!.Click += (_, _) =>
        {
            viewModel.StartAll();
            RefreshStatus();
        };
    }

    private void RefreshStatus() =>
        this.FindControl<TextBlock>("StatusText")!.Text = _viewModel.StatusText;
}
