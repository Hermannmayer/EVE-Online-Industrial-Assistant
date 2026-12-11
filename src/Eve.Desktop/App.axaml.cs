using Avalonia;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;
using Eve.Desktop.Composition;
using Eve.Desktop.Dialogs;
using Eve.Desktop.Diagnostics;

namespace Eve.Desktop;

public partial class App : Avalonia.Application
{
    private AppServices? _services;

    public override void Initialize() => AvaloniaXamlLoader.Load(this);

    public override void OnFrameworkInitializationCompleted()
    {
        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
        {
            _services = AppServices.Create(Program.InitialPageKey());
            CrashReporter.Install(_services.Paths, _services.Logger);

            _services.EnsureSchemasInitialized();
            var readiness = _services.CheckDataReadiness();

            if (readiness.IsReady)
            {
                desktop.MainWindow = _services.CreateMainWindow();
            }
            else
            {
                var wizard = new InitWizardWindow
                {
                    DataContext = _services.CreateInitWizardViewModel(autoMode: true),
                };

                wizard.Closed += (_, _) =>
                {
                    var previous = _services;
                    _services = AppServices.Create(Program.InitialPageKey());
                    var mainWindow = _services.CreateMainWindow();
                    desktop.MainWindow = mainWindow;
                    mainWindow.Show();
                    previous?.Dispose();
                };

                desktop.MainWindow = wizard;
            }

            desktop.Exit += (_, _) => _services?.Dispose();
        }

        base.OnFrameworkInitializationCompleted();
    }
}
