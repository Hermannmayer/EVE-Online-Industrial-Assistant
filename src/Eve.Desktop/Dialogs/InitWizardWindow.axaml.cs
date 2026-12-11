using System.ComponentModel;
using System.Diagnostics;
using Avalonia.Controls;
using Avalonia.Interactivity;
using Eve.Infrastructure;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>10 步 DAG 数据初始化向导窗口。</summary>
public partial class InitWizardWindow : Window
{
    private InitWizardViewModel? _hookedVm;

    public InitWizardWindow()
    {
        InitializeComponent();
        DataContextChanged += OnDataContextChanged;
        Loaded += OnLoaded;
    }

    private void OnLoaded(object? sender, RoutedEventArgs e)
    {
        if (_hookedVm is not null)
        {
            _ = _hookedVm.RefreshStepStatusAsync();
        }
    }

    protected override void OnClosing(WindowClosingEventArgs e)
    {
        if (_hookedVm?.IsRunning == true)
        {
            _hookedVm.CancelRunning();
        }

        base.OnClosing(e);
    }

    private void OnOpenLogsClick(object? sender, RoutedEventArgs e)
    {
        var dir = !string.IsNullOrWhiteSpace(_hookedVm?.LogDirectory)
            ? _hookedVm.LogDirectory
            : AppPaths.Resolve().LogsDirectory;

        try
        {
            Directory.CreateDirectory(dir);
            Process.Start(new ProcessStartInfo(dir) { UseShellExecute = true });
        }
        catch (Win32Exception)
        {
        }
        catch (InvalidOperationException)
        {
        }
        catch (IOException)
        {
        }
    }

    private void OnDataContextChanged(object? sender, EventArgs e)
    {
        if (_hookedVm is not null)
        {
            _hookedVm.CloseRequested -= OnCloseRequested;
            _hookedVm = null;
        }

        if (DataContext is InitWizardViewModel vm)
        {
            _hookedVm = vm;
            vm.CloseRequested += OnCloseRequested;
        }
    }

    private void OnCloseRequested(bool ok) => Close(ok);
}
