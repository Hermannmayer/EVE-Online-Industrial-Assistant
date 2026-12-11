using Avalonia.Controls;

namespace Eve.Desktop.Dialogs;

/// <summary>Modal window wrapping <see cref="Eve.Presentation.Settings.SettingsViewModel"/>.</summary>
public partial class SystemSettingsWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="SystemSettingsWindow"/>.</summary>
    public SystemSettingsWindow()
    {
        InitializeComponent();
        CloseButton.Click += (_, _) => Close(true);
    }
}
