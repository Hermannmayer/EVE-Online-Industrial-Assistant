using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>Modal window for <see cref="ResearchCostViewModel"/>.</summary>
public partial class ResearchCostWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="ResearchCostWindow"/>.</summary>
    public ResearchCostWindow()
    {
        InitializeComponent();
        Opened += (_, _) =>
        {
            if (DataContext is ResearchCostViewModel vm)
            {
                vm.Compute();
            }
        };
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is ResearchCostViewModel vm)
        {
            vm.RequestClose = result => Close(result);
        }
    }
}
