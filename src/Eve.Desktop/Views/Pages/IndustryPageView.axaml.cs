using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Threading;
using Eve.Desktop.Platform;
using Eve.Desktop.Views;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Pages;
using Eve.Presentation.Plans;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 3：工业制造视图（5 区 + 20 列计划表 + 甘特图）。</summary>
public partial class IndustryPageView : UserControl
{
    private IndustryViewModel? _vm;
    private LauncherWindow? _launcherWindow;
    private readonly DispatcherTimer _countdownTimer;

    /// <summary>创建工业制造视图。</summary>
    public IndustryPageView()
    {
        InitializeComponent();

        _countdownTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        _countdownTimer.Tick += (_, _) =>
        {
            if (IsVisible && DataContext is IndustryViewModel vm)
            {
                vm.PlanTable.TickCountdown();
            }
        };

        GanttChart.PlanSelected += (_, planId) =>
        {
            if (DataContext is IndustryViewModel vm)
            {
                vm.SelectPlanById(planId);
            }
        };

        BlueprintInputBox.KeyDown += (_, e) =>
        {
            if (DataContext is not IndustryViewModel vm)
            {
                return;
            }

            if (e.Key == Key.Enter)
            {
                vm.SelectFirstBlueprintSuggestion();
                e.Handled = true;
            }
            else if (e.Key == Key.Escape)
            {
                vm.IsBlueprintSuggestOpen = false;
                e.Handled = true;
            }
            else if (e.Key == Key.Down && vm.BlueprintSuggestions.Count > 0)
            {
                vm.IsBlueprintSuggestOpen = true;
                BlueprintSuggestList.SelectedIndex = 0;
                BlueprintSuggestList.Focus();
                e.Handled = true;
            }
        };

        BlueprintSuggestList.SelectionChanged += (_, _) =>
        {
            if (DataContext is IndustryViewModel vm && BlueprintSuggestList.SelectedItem is QuerySuggestItem item)
            {
                vm.SelectBlueprintSuggestionCommand.Execute(item);
                BlueprintSuggestList.SelectedItem = null;
            }
        };

        AttachedToVisualTree += (_, _) =>
        {
            _countdownTimer.Start();
            if (DataContext is IndustryViewModel vm)
            {
                vm.EnsureLoaded();
            }
        };

        DetachedFromVisualTree += (_, _) => _countdownTimer.Stop();
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.OpenLauncherRequested -= OnOpenLauncherRequested;
            _vm.OpenCreatePlanRequested -= OnOpenCreatePlanRequested;
            _vm.OpenSummaryGridRequested -= OnOpenSummaryGridRequested;
        }

        _vm = DataContext as IndustryViewModel;
        if (_vm is not null)
        {
            _vm.OpenLauncherRequested += OnOpenLauncherRequested;
            _vm.OpenCreatePlanRequested += OnOpenCreatePlanRequested;
            _vm.OpenSummaryGridRequested += OnOpenSummaryGridRequested;
        }
    }

    private void OnOpenLauncherRequested(LauncherViewModel launcherVm)
    {
        if (_launcherWindow is not null)
        {
            _launcherWindow.DataContext = launcherVm;
            if (!_launcherWindow.IsVisible)
            {
                _launcherWindow.Show();
            }

            _launcherWindow.Activate();
            WindowPinHelper.ApplyPin(_launcherWindow, _launcherWindow.Topmost);
            return;
        }

        _launcherWindow = new LauncherWindow { DataContext = launcherVm };
        _launcherWindow.Closed += (_, _) => _launcherWindow = null;
        _launcherWindow.Show();
    }

    private void OnOpenCreatePlanRequested(CreatePlanViewModel createVm)
    {
        if (TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var win = new CreatePlanWindow
        {
            DataContext = createVm,
            Topmost = WindowPinHelper.IsWindowTopmost(owner),
        };
        _ = win.ShowDialog<bool?>(owner);
    }

    private void OnOpenSummaryGridRequested(SummaryGridViewModel summaryVm)
    {
        if (TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var win = new SummaryGridWindow
        {
            DataContext = summaryVm,
            Topmost = WindowPinHelper.IsWindowTopmost(owner),
        };
        _ = win.ShowDialog<bool?>(owner);
    }
}
