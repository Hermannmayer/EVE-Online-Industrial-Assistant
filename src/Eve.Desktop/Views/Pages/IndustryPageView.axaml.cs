using Avalonia.Controls;
using Eve.Presentation.Plans;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 3：工业制造视图（5 区 + 20 列计划表 + 甘特图）。</summary>
public partial class IndustryPageView : UserControl
{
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

        ProcurementButton.Click += (_, _) =>
        {
            if (DataContext is IndustryViewModel vm)
            {
                vm.SelectedView = 3;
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
}
