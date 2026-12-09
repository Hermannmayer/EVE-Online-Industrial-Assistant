using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Commands;
using Eve.Domain.Blueprints;

namespace Eve.Presentation.Blueprints;

/// <summary>One row of the blueprint import review.</summary>
public sealed partial class BlueprintReviewRowViewModel : ViewModelBase
{
    /// <summary>Create a row.</summary>
    /// <param name="blueprintTypeId">Blueprint type id.</param>
    /// <param name="name">Display name.</param>
    /// <param name="isBpo">True for originals.</param>
    /// <param name="meLevel">ME level.</param>
    /// <param name="teLevel">TE level.</param>
    /// <param name="clipRuns">Per-copy runs from the paste.</param>
    /// <param name="existing">Rows already stored.</param>
    /// <param name="occupied">Row ids an active plan uses.</param>
    public BlueprintReviewRowViewModel(
        int blueprintTypeId,
        string name,
        bool isBpo,
        int meLevel,
        int teLevel,
        IReadOnlyList<int> clipRuns,
        IReadOnlyList<BlueprintRowSnapshot> existing,
        IReadOnlyCollection<long> occupied)
    {
        BlueprintTypeId = blueprintTypeId;
        Name = name;
        IsBpo = isBpo;
        MeLevel = meLevel;
        TeLevel = teLevel;
        ClipRuns = clipRuns;
        Existing = existing;
        Occupied = occupied;

        ExistingCount = existing.Sum(row => Math.Max(row.Quantity, 1));
        ClipboardCount = clipRuns.Count;
        Delta = ClipboardCount - ExistingCount;

        // Deletion is the only irreversible action, and it can detach an active plan.
        // Default-checking it would let one click wipe the blueprints the paste misses.
        IsChecked = Delta >= 0;
    }

    /// <summary>Blueprint type id.</summary>
    public int BlueprintTypeId { get; }

    /// <summary>Display name.</summary>
    public string Name { get; }

    /// <summary>True for originals.</summary>
    public bool IsBpo { get; }

    /// <summary>ME level.</summary>
    public int MeLevel { get; }

    /// <summary>TE level.</summary>
    public int TeLevel { get; }

    /// <summary>Runs per copy from the paste.</summary>
    public IReadOnlyList<int> ClipRuns { get; }

    /// <summary>Rows already stored.</summary>
    public IReadOnlyList<BlueprintRowSnapshot> Existing { get; }

    /// <summary>Stored row ids an active plan uses.</summary>
    public IReadOnlyCollection<long> Occupied { get; }

    /// <summary>Whether this row is included in the import.</summary>
    [ObservableProperty]
    public partial bool IsChecked { get; set; }

    /// <summary>Copies already stored.</summary>
    public int ExistingCount { get; }

    /// <summary>Copies in the paste.</summary>
    public int ClipboardCount { get; }

    /// <summary>Change in copy count.</summary>
    public int Delta { get; }

    /// <summary>Attribute summary: kind, ME, TE, and the run range.</summary>
    public string AttributeText
    {
        get
        {
            var kind = IsBpo ? "原图" : "拷贝";
            var text = kind + " ME" + MeLevel.ToString(CultureInfo.InvariantCulture)
                + " TE" + TeLevel.ToString(CultureInfo.InvariantCulture);
            var values = RunsValues();
            if (!IsBpo && values.Count > 0)
            {
                var first = values[0].ToString(CultureInfo.InvariantCulture);
                var last = values[values.Count - 1].ToString(CultureInfo.InvariantCulture);
                text += "  流程" + (values.Count == 1 ? first : first + "~" + last);
            }

            return text;
        }
    }

    /// <summary>Change text shown in the delta column.</summary>
    public string DeltaText => Delta > 0
        ? "+" + Delta.ToString(CultureInfo.InvariantCulture)
        : Delta.ToString(CultureInfo.InvariantCulture);

    /// <summary>Whether this row would delete stored blueprints.</summary>
    public bool IsDeletion => Delta < 0;

    /// <summary>How many stored rows a plan prevents removing.</summary>
    public int BlockedCount => Existing.Count(row => Occupied.Contains(row.Id));

    /// <summary>Distinct run values across both sides, ascending.</summary>
    /// <returns>Run values.</returns>
    private List<int> RunsValues()
    {
        var values = new SortedSet<int>(ClipRuns);
        foreach (var row in Existing)
        {
            values.Add(row.Runs);
        }

        return [.. values];
    }
}

/// <summary>Blueprint paste import review.</summary>
/// <remarks>
/// <para>
/// Mirrors v1: the user sees what will be added, updated and removed, and chooses per
/// row before anything is written.
/// </para>
/// <para>
/// The per-row choice is not a nicety. A full sync removes every stored blueprint the
/// paste does not cover, so without this step one click could empty a hangar.
/// </para>
/// </remarks>
public sealed partial class BlueprintReviewViewModel : ViewModelBase
{
    private readonly IBlueprintSyncCommand? _command;
    private readonly Action? _onApplied;
    private readonly int _hangarId;

    /// <summary>Create the review.</summary>
    /// <param name="hangarId">Target hangar.</param>
    /// <param name="rows">Rows to review.</param>
    /// <param name="command">Write command.</param>
    /// <param name="onApplied">Called after a successful apply.</param>
    public BlueprintReviewViewModel(
        int hangarId,
        IEnumerable<BlueprintReviewRowViewModel> rows,
        IBlueprintSyncCommand? command = null,
        Action? onApplied = null)
    {
        _hangarId = hangarId;
        _command = command;
        _onApplied = onApplied;

        foreach (var row in rows)
        {
            Rows.Add(row);
        }

        RefreshSummary();
    }

    /// <summary>Rows under review.</summary>
    public ObservableCollection<BlueprintReviewRowViewModel> Rows { get; } = [];

    /// <summary>Whether full sync is selected; false means incremental.</summary>
    [ObservableProperty]
    public partial bool IsFullSync { get; set; } = true;

    /// <summary>Whether apply is possible.</summary>
    [ObservableProperty]
    public partial bool CanApply { get; set; }

    /// <summary>Summary line.</summary>
    [ObservableProperty]
    public partial string SummaryText { get; set; } = string.Empty;

    /// <summary>Status line after applying.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Raised after a successful apply so the host can close the dialog.</summary>
    public event EventHandler? Applied;

    /// <summary>Check every row.</summary>
    [RelayCommand]
    public void CheckAll() => SetAll(true);

    /// <summary>Uncheck every row.</summary>
    [RelayCommand]
    public void UncheckAll() => SetAll(false);

    /// <summary>Apply the checked rows.</summary>
    /// <remarks>Side effect: writes user.user_blueprints.</remarks>
    [RelayCommand]
    public void Apply()
    {
        if (_command is null)
        {
            StatusText = "只读模式：无法导入。";
            return;
        }

        var groups = Rows
            .Where(row => row.IsChecked)
            .Select(row => new BlueprintSyncGroup(
                row.BlueprintTypeId,
                row.IsBpo,
                row.MeLevel,
                row.TeLevel,
                row.ClipRuns,
                row.Existing,
                row.ClipboardCount))
            .ToList();

        if (groups.Count == 0)
        {
            StatusText = "没有勾选任何一项。";
            return;
        }

        try
        {
            var mode = IsFullSync ? BlueprintSyncMode.Full : BlueprintSyncMode.Incremental;
            var result = _command.Apply(_hangarId, groups, mode);
            StatusText = result.Message;
            _onApplied?.Invoke();
            Applied?.Invoke(this, EventArgs.Empty);
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "导入失败：" + ex.Message;
        }
    }

    /// <summary>Recompute the summary line.</summary>
    public void RefreshSummary()
    {
        var checkedRows = Rows.Where(row => row.IsChecked).ToList();
        var additions = checkedRows.Count(row => row.Delta > 0);
        var removals = checkedRows.Count(row => row.Delta < 0);
        var blocked = checkedRows.Sum(row => row.BlockedCount);

        var text = "共 " + Rows.Count.ToString(CultureInfo.InvariantCulture)
            + " 组，已勾选 " + checkedRows.Count.ToString(CultureInfo.InvariantCulture) + " 组";
        if (additions > 0)
        {
            text += "，增加 " + additions.ToString(CultureInfo.InvariantCulture) + " 组";
        }

        if (removals > 0)
        {
            text += "，减少 " + removals.ToString(CultureInfo.InvariantCulture) + " 组";
        }

        if (blocked > 0)
        {
            text += "，" + blocked.ToString(CultureInfo.InvariantCulture) + " 张因被计划占用会保留";
        }

        SummaryText = text;
        CanApply = checkedRows.Count > 0 && _command is not null;
    }

    private void SetAll(bool value)
    {
        foreach (var row in Rows)
        {
            row.IsChecked = value;
        }

        RefreshSummary();
    }

    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}