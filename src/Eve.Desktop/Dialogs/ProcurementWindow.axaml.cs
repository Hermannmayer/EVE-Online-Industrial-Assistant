using Avalonia.Controls;
using Eve.Presentation.Procurement;

namespace Eve.Desktop.Dialogs;

/// <summary>Modal window for <see cref="ProcurementViewModel"/>.</summary>
public partial class ProcurementWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="ProcurementWindow"/>.</summary>
    public ProcurementWindow()
    {
        InitializeComponent();
        CloseButton.Click += (_, _) => Close(true);
        Opened += (_, _) =>
        {
            if (DataContext is ProcurementViewModel vm)
            {
                vm.EnsureLoaded();
            }
        };
    }
}
