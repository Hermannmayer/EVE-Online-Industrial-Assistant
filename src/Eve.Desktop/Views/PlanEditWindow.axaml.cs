using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Plans;

namespace Eve.Desktop.Views;

/// <summary>Plan edit dialog.</summary>
public partial class PlanEditWindow : Window
{
    /// <summary>Create the dialog.</summary>
    public PlanEditWindow()
    {
        AvaloniaXamlLoader.Load(this);

        // Closing is window behaviour, not view-model state.
        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close();

        DataContextChanged += (_, _) =>
        {
            if (DataContext is PlanEditViewModel viewModel)
            {
                viewModel.Saved += (_, _) => Close();
            }
        };
    }
}