using Avalonia.Controls;
using Eve.Desktop.Views;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Plans;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 3：工业制造视图（5 区 + 20 列计划表 + 甘特图）。</summary>
public partial class IndustryPageView : UserControl
{
    private IndustryViewModel? _vm;

    /// <summary>创建工业制造视图。</summary>
    public IndustryPageView()
    {
        InitializeComponent();

        GanttChart.PlanSelected += (_, planId) =>
        {
            if (DataContext is IndustryViewModel vm)
            {
                vm.SelectPlanById(planId);
            }
        };

        AttachedToVisualTree += (_, _) =>
        {
            if (DataContext is IndustryViewModel vm)
            {
                vm.EnsureLoaded();
            }
        };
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
        if (TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var win = new LauncherWindow { DataContext = launcherVm };
        _ = win.ShowDialog<bool?>(owner);
    }

    private void OnOpenCreatePlanRequested(CreatePlanViewModel createVm)
    {
        if (TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var win = new CreatePlanWindow { DataContext = createVm };
        _ = win.ShowDialog<bool?>(owner);
    }

    private void OnOpenSummaryGridRequested(SummaryGridViewModel summaryVm)
    {
        if (TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var win = new SummaryGridWindow { DataContext = summaryVm };
        _ = win.ShowDialog<bool?>(owner);
    }
}
