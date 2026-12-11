using System.ComponentModel;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Threading;
using Eve.Desktop.Platform;
using Eve.Presentation.Shell;

namespace Eve.Desktop.Views;

/// <summary>主窗口。</summary>
public partial class MainWindow : Window
{
    private MainWindowViewModel? _hookedVm;
    private readonly DispatcherTimer _autoUpdateTimer;

    /// <summary>创建窗口。</summary>
    public MainWindow()
    {
        InitializeComponent();

        _autoUpdateTimer = new DispatcherTimer();
        _autoUpdateTimer.Tick += (_, _) =>
        {
            if (DataContext is MainWindowViewModel vm
                && vm.AutoUpdateEnabled
                && vm.RefreshPricesCommand.CanExecute(null))
            {
                vm.RefreshPricesCommand.Execute(null);
            }
        };

        NavPanel.HangarClicked += (_, _) => OpenBottomDialog("hangar");
        NavPanel.CharacterClicked += (_, _) => OpenBottomDialog("character");
        NavPanel.SystemClicked += (_, _) => OpenBottomDialog("system");

        WindowPinHelper.AttachPinReassertion(this, () => (DataContext as MainWindowViewModel)?.IsPinned == true);
        DataContextChanged += OnDataContextChanged;
        Opened += (_, _) => FitToScreen();
    }

    private void OnDataContextChanged(object? sender, EventArgs e)
    {
        if (_hookedVm is not null)
        {
            _hookedVm.PropertyChanged -= OnViewModelPropertyChanged;
            _hookedVm = null;
        }

        if (DataContext is MainWindowViewModel vm)
        {
            _hookedVm = vm;
            vm.PropertyChanged += OnViewModelPropertyChanged;
            WindowPinHelper.ApplyPin(this, vm.IsPinned);
            SyncAutoUpdateTimer(vm);
        }
    }

    private void OnViewModelPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (DataContext is not MainWindowViewModel vm)
        {
            return;
        }

        if (e.PropertyName == nameof(MainWindowViewModel.IsPinned))
        {
            WindowPinHelper.ApplyPin(this, vm.IsPinned);
        }
        else if (e.PropertyName == nameof(MainWindowViewModel.AutoUpdateEnabled))
        {
            SyncAutoUpdateTimer(vm);
        }
    }

    private void SyncAutoUpdateTimer(MainWindowViewModel vm)
    {
        _autoUpdateTimer.Interval = TimeSpan.FromMinutes(Math.Max(1, vm.AutoUpdateIntervalMinutes));
        if (vm.AutoUpdateEnabled)
        {
            _autoUpdateTimer.Start();
        }
        else
        {
            _autoUpdateTimer.Stop();
        }
    }

    protected override void OnClosing(WindowClosingEventArgs e)
    {
        _autoUpdateTimer.Stop();

        if (DataContext is MainWindowViewModel vm)
        {
            vm.CloseAllToolWindows();
        }

        foreach (var owned in OwnedWindows.ToArray())
        {
            try
            {
                owned.Close();
            }
            catch (InvalidOperationException)
            {
            }
        }

        base.OnClosing(e);
    }

    private void FitToScreen()
    {
        var screen = Screens.ScreenFromWindow(this) ?? Screens.Primary;
        if (screen is null)
        {
            return;
        }

        var area = screen.WorkingArea;
        var scale = screen.Scaling <= 0 ? 1.0 : screen.Scaling;

        var logicalWidth = area.Width / scale;
        var logicalHeight = area.Height / scale;

        var targetWidth = Math.Clamp(logicalWidth * 0.62, MinWidth, logicalWidth);
        var targetHeight = Math.Clamp(logicalHeight * 0.78, MinHeight, logicalHeight);

        Width = Math.Round(targetWidth);
        Height = Math.Round(targetHeight);

        Position = new PixelPoint(
            area.X + (int)Math.Round((area.Width - (Width * scale)) / 2),
            area.Y + (int)Math.Round((area.Height - (Height * scale)) / 2));
    }

    private void OpenBottomDialog(string kind)
    {
        if (DataContext is MainWindowViewModel viewModel)
        {
            viewModel.OpenBottomDialogCommand.Execute(kind);
        }
    }
}
