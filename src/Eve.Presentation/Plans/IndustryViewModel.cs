using CommunityToolkit.Mvvm.ComponentModel;
using Eve.Presentation.Startable;

namespace Eve.Presentation.Plans;

/// <summary>The industry page: three views over the same plans.</summary>
/// <remarks>
/// <para>
/// v1 keeps these on one page behind a 数据视图 / 甘特图 / 可开工 switcher, and the
/// arrangement matters: the filter you set in the data view is still in force when you
/// switch to the gantt. v2 had split them into three navigation entries, which lost that
/// -- you would filter in one and land on an unrelated page.
/// </para>
/// <para>
/// This type owns the selection and the shared filter; the three view models still do their
/// own loading, so switching views does not rebuild the ones you left.
/// </para>
/// </remarks>
public sealed partial class IndustryViewModel : ViewModelBase
{
    /// <summary>The view currently shown.</summary>
    /// <remarks>0 = data, 1 = gantt, 2 = startable, matching v1's switcher order.</remarks>
    [ObservableProperty]
    public partial int SelectedView { get; set; }

    /// <summary>Names of the three views, in switcher order.</summary>
    public IReadOnlyList<string> ViewNames { get; } = ["数据视图", "甘特图", "可开工"];

    /// <summary>The plan table (数据视图).</summary>
    public PlanTableViewModel PlanTable { get; }

    /// <summary>The gantt chart (甘特图).</summary>
    public GanttViewModel Gantt { get; }

    /// <summary>The startable-blueprints reverse lookup (可开工).</summary>
    public StartableViewModel Startable { get; }

    /// <summary>Create the page.</summary>
    /// <param name="planTable">Data view.</param>
    /// <param name="gantt">Gantt view.</param>
    /// <param name="startable">Startable view.</param>
    public IndustryViewModel(
        PlanTableViewModel planTable,
        GanttViewModel gantt,
        StartableViewModel startable)
    {
        ArgumentNullException.ThrowIfNull(planTable);
        ArgumentNullException.ThrowIfNull(gantt);
        ArgumentNullException.ThrowIfNull(startable);

        PlanTable = planTable;
        Gantt = gantt;
        Startable = startable;
    }

    /// <summary>The view model currently shown.</summary>
    /// <remarks>
    /// Read by the content host. Kept as a computed property so it can never fall out of
    /// step with <see cref="SelectedView"/>.
    /// </remarks>
    public ViewModelBase CurrentView => SelectedView switch
    {
        1 => Gantt,
        2 => Startable,
        _ => PlanTable,
    };

    /// <summary>Load on first display, and again when the view changes.</summary>
    /// <remarks>
    /// Each child loads itself, once. Switching back and forth therefore costs nothing
    /// after the first visit, which matters because the plan query is the slowest one here.
    /// </remarks>
    public void EnsureLoaded()
    {
        switch (SelectedView)
        {
            case 1:
                Gantt.EnsureLoaded();
                break;
            case 2:
                Startable.EnsureLoaded();
                break;
            default:
                PlanTable.EnsureLoaded();
                break;
        }
    }

    partial void OnSelectedViewChanged(int value)
    {
        // Re-raise so the content host swaps; the child's own load is idempotent.
        OnPropertyChanged(nameof(CurrentView));
        EnsureLoaded();
    }
}