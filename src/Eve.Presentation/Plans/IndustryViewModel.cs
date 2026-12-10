using CommunityToolkit.Mvvm.ComponentModel;
using Eve.Presentation.Procurement;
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
    public IReadOnlyList<string> ViewNames { get; } = ["数据视图", "甘特图", "可开工", "采购助手"];


    /// <summary>Status filter choices, matching v1's five labels.</summary>
    public IReadOnlyList<string> StatusFilters { get; } = ["全部", "待排", "运行中", "待下线", "已完成"];

    /// <summary>Capacity-line filter choices, matching v1's three lines.</summary>
    public IReadOnlyList<string> LineFilters { get; } = ["全部", "制造", "科研", "反应"];

    /// <summary>Selected status filter index.</summary>
    [ObservableProperty]
    public partial int StatusFilterIndex { get; set; }

    /// <summary>Selected capacity-line filter index.</summary>
    [ObservableProperty]
    public partial int LineFilterIndex { get; set; }

    /// <summary>Line labels paired with the values the domain uses.</summary>
    /// <remarks>
    /// Kept next to the labels rather than derived from them: a label is display text and
    /// may be translated, while the value has to stay stable because the domain matches on
    /// it. Deriving one from the other would break the filter the first time a label changed.
    /// </remarks>
    private static readonly string[] LineValues =
        [string.Empty, "manufacturing", "research", "reaction"];
    /// <summary>The plan table (数据视图).</summary>
    public PlanTableViewModel PlanTable { get; }

    /// <summary>The gantt chart (甘特图).</summary>
    public GanttViewModel Gantt { get; }

    /// <summary>The startable-blueprints reverse lookup (可开工).</summary>
    public StartableViewModel Startable { get; }

    /// <summary>Materials to buy for in-progress plans (采购助手).</summary>
    /// <remarks>
    /// v1 reaches this from a button on the industry page rather than from its own nav
    /// entry: the list only means anything as a consequence of the plans above it.
    /// </remarks>
    public ProcurementViewModel Procurement { get; }

    /// <summary>Create the page.</summary>
    /// <param name="planTable">Data view.</param>
    /// <param name="gantt">Gantt view.</param>
    /// <param name="startable">Startable view.</param>
    public IndustryViewModel(
        PlanTableViewModel planTable,
        GanttViewModel gantt,
        StartableViewModel startable,
        ProcurementViewModel procurement)
    {
        ArgumentNullException.ThrowIfNull(planTable);
        ArgumentNullException.ThrowIfNull(gantt);
        ArgumentNullException.ThrowIfNull(startable);

        PlanTable = planTable;
        Gantt = gantt;
        Startable = startable;
        Procurement = procurement;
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
        3 => Procurement,
        _ => PlanTable,
    };

    /// <summary>Load on first display, and again when the view changes.</summary>
    /// <remarks>
    /// Each child loads itself, once. Switching back and forth therefore costs nothing
    /// after the first visit, which matters because the plan query is the slowest one here.
    /// </remarks>
    public void EnsureLoaded()
    {
        // Push before loading. A filter index assigned in a field initializer writes the
        // backing field directly, so OnStatusFilterIndexChanged never runs and the child
        // would load unfiltered while the combo box already showed a value.
        PushFilters();

        switch (SelectedView)
        {
            case 1:
                Gantt.EnsureLoaded();
                break;
            case 2:
                Startable.EnsureLoaded();
                break;
            case 3:
                Procurement.EnsureLoaded();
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

    /// <summary>Push the current filters down to the views that honour them.</summary>
    /// <remarks>
    /// Only the plan-backed views filter: the startable view lists blueprints derivable from
    /// inventory, which has nothing to do with a plan's status. v1 behaves the same way.
    /// </remarks>
    private void PushFilters()
    {
        var status = StatusFilterIndex >= 0 && StatusFilterIndex < StatusFilters.Count
            ? StatusFilters[StatusFilterIndex]
            : "全部";
        var line = LineFilterIndex >= 0 && LineFilterIndex < LineValues.Length
            ? LineValues[LineFilterIndex]
            : string.Empty;

        PlanTable.SetFilter(status, line);
    }

    partial void OnStatusFilterIndexChanged(int value) => PushFilters();

    partial void OnLineFilterIndexChanged(int value) => PushFilters();
}