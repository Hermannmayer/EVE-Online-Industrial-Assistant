using Avalonia.Controls;
using Avalonia.Interactivity;

namespace Eve.Desktop.Views;

/// <summary>The industry page: one page, three views.</summary>
/// <remarks>
/// The switcher is wired in code rather than bound because the shared filter has to survive
/// a switch: the view model owns it, and the radio buttons only tell it which view is wanted.
/// </remarks>
public partial class IndustryView : UserControl
{
    /// <summary>Create the view.</summary>
    public IndustryView()
    {
        InitializeComponent();

        this.FindControl<RadioButton>("ViewSwitch0")!.Click += (_, _) => Select(0);
        this.FindControl<RadioButton>("ViewSwitch1")!.Click += (_, _) => Select(1);
        this.FindControl<RadioButton>("ViewSwitch2")!.Click += (_, _) => Select(2);
        this.FindControl<RadioButton>("ViewSwitch3")!.Click += (_, _) => Select(3);

        AttachedToVisualTree += (_, _) => (DataContext as Eve.Presentation.Plans.IndustryViewModel)?.EnsureLoaded();
    }

    private void Select(int index)
    {
        if (DataContext is Eve.Presentation.Plans.IndustryViewModel viewModel)
        {
            viewModel.SelectedView = index;
        }
    }
}
