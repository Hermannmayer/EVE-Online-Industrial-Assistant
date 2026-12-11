using System.ComponentModel;
using Avalonia.Controls;
using Avalonia.Styling;
using Eve.Presentation.Settings;

namespace Eve.Desktop.Dialogs;

/// <summary>Modal window wrapping <see cref="SettingsViewModel"/>.</summary>
public partial class SystemSettingsWindow : Window
{
    private SettingsViewModel? _vm;

    /// <summary>Initializes a new instance of <see cref="SystemSettingsWindow"/>.</summary>
    public SystemSettingsWindow()
    {
        InitializeComponent();
        CloseButton.Click += (_, _) => Close(true);
    }

    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.PropertyChanged -= OnVmPropertyChanged;
        }

        _vm = DataContext as SettingsViewModel;
        if (_vm is not null)
        {
            _vm.PropertyChanged += OnVmPropertyChanged;
        }
    }

    private void OnVmPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(SettingsViewModel.IsDarkTheme)
            && _vm is not null
            && Avalonia.Application.Current is { } app)
        {
            app.RequestedThemeVariant = _vm.IsDarkTheme ? ThemeVariant.Dark : ThemeVariant.Light;
        }
    }
}
