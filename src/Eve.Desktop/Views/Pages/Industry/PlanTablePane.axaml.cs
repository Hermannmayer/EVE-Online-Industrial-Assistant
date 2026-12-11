using Avalonia.Controls;
using Eve.Presentation.Plans;

namespace Eve.Desktop.Views.Pages.Industry;

/// <summary>20 列生产计划表格面板。</summary>
public partial class PlanTablePane : UserControl
{
    /// <summary>创建计划表格面板。</summary>
    public PlanTablePane()
    {
        InitializeComponent();

        DataContextChanged += (_, _) =>
        {
            if (DataContext is PlanTableViewModel vm)
            {
                PlanGrid.RowContextMenuItems = vm.BuildContextMenuItems();
            }
        };
    }
}
