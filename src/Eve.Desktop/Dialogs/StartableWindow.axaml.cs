using Avalonia.Controls;
using Eve.Presentation.Startable;

namespace Eve.Desktop.Dialogs;

/// <summary>Modal window for <see cref="StartableViewModel"/>.</summary>
public partial class StartableWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="StartableWindow"/>.</summary>
    public StartableWindow()
    {
        InitializeComponent();
        CloseButton.Click += (_, _) => Close(true);
        Opened += (_, _) =>
        {
            if (DataContext is StartableViewModel vm)
            {
                vm.EnsureLoaded();
            }
        };
    }
}
