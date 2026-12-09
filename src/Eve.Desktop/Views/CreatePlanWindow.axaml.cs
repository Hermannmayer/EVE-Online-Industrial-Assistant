using Avalonia.Controls;
using Avalonia.Interactivity;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Plans;

namespace Eve.Desktop.Views;

/// <summary>New-plan dialog window.</summary>
public partial class CreatePlanWindow : Window
{
    /// <summary>Create the window.</summary>
    public CreatePlanWindow()
    {
        AvaloniaXamlLoader.Load(this);

        // Cancel has no command: closing a dialog is window behaviour, not view-model
        // state, and threading it through the view model would only add indirection.
        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close();

        // Close on success so the caller does not have to poll for it.
        DataContextChanged += (_, _) =>
        {
            if (DataContext is CreatePlanViewModel viewModel)
            {
                viewModel.Created += (_, _) => Close();
            }
        };
    }
}