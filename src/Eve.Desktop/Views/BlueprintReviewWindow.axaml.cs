using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Blueprints;

namespace Eve.Desktop.Views;

/// <summary>Blueprint import review dialog.</summary>
public partial class BlueprintReviewWindow : Window
{
    /// <summary>Create the dialog.</summary>
    public BlueprintReviewWindow()
    {
        AvaloniaXamlLoader.Load(this);

        // Closing is window behaviour, not view-model state.
        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close();

        DataContextChanged += (_, _) =>
        {
            if (DataContext is BlueprintReviewViewModel viewModel)
            {
                viewModel.Applied += (_, _) => Close();
            }
        };
    }
}