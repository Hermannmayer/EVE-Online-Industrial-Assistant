using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;
using Avalonia.Threading;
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
            desktop.ShutdownMode = ShutdownMode.OnExplicitShutdown;

            _services = AppServices.Create(Program.InitialPageKey());
            CrashReporter.Install(_services.Paths, _services.Logger);

            _services.EnsureSchemasInitialized();
            var readiness = _services.CheckDataReadiness();

            if (readiness.IsReady)
            {
                LaunchMainWindow(desktop);
            }
            else
            {
                var wizard = new InitWizardWindow
                {
                    DataContext = _services.CreateInitWizardViewModel(autoMode: true),
                };

                wizard.Closed += (_, _) => LaunchMainWindow(desktop, previous: _services);
                desktop.MainWindow = wizard;
            }

            desktop.Exit += (_, _) => _services?.Dispose();
        }

        base.OnFrameworkInitializationCompleted();
    }

    private void LaunchMainWindow(IClassicDesktopStyleApplicationLifetime desktop, AppServices? previous = null)
    {
        if (previous is not null)
        {
            _services = AppServices.Create(Program.InitialPageKey());
        }

        var mainWindow = _services!.CreateMainWindow();
        mainWindow.Closed += (_, _) => desktop.Shutdown();
        desktop.MainWindow = mainWindow;
        mainWindow.Show();
        desktop.ShutdownMode = ShutdownMode.OnMainWindowClose;

        if (previous is not null)
        {
            Dispatcher.UIThread.Post(previous.Dispose, DispatcherPriority.Background);
        }
    }
}
