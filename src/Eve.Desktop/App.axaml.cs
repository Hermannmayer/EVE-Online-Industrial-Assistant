using Avalonia;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;
using Eve.Desktop.Composition;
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
            desktop.MainWindow = _services.CreateMainWindow();
            desktop.Exit += (_, _) => _services?.Dispose();
        }

        base.OnFrameworkInitializationCompleted();
    }
}
