using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Commands;

namespace Eve.Presentation.Plans;

/// <summary>Edit dialog for one production plan.</summary>
/// <remarks>
/// <para>
/// Saving applies the field changes and then recalculates the derived columns from current
/// prices, so the profit figure always matches the runs and ME it claims to come from.
/// </para>
/// <para>
/// Runs and parallels are rejected rather than clamped when non-positive: a plan with zero
/// runs would sit in the list contributing nothing, and the user would not know why.
/// ME and TE are clamped to their legal ranges, matching the spin boxes in v1.
/// </para>
/// </remarks>
public sealed partial class PlanEditViewModel : ViewModelBase
{
    /// <summary>ME upper bound.</summary>
    public const int MaxMe = 10;

    /// <summary>TE upper bound.</summary>
    public const int MaxTe = 20;

    private readonly IPlanEditCommand? _command;
    private readonly Action? _onSaved;
    private readonly long _planId;

    /// <summary>Create the dialog.</summary>
    /// <param name="planId">Plan id.</param>
    /// <param name="runs">Current runs.</param>
    /// <param name="parallels">Current parallels.</param>
    /// <param name="meLevel">Current ME.</param>
    /// <param name="teLevel">Current TE.</param>
    /// <param name="notes">Current note.</param>
    /// <param name="characterName">Current character.</param>
    /// <param name="command">Edit command.</param>
    /// <param name="onSaved">Called after a successful save.</param>
    public PlanEditViewModel(
        long planId,
        int runs,
        int parallels,
        int meLevel,
        int teLevel,
        string? notes,
        string? characterName,
        IPlanEditCommand? command = null,
        Action? onSaved = null)
    {
        _planId = planId;
        _command = command;
        _onSaved = onSaved;

        Runs = runs.ToString(CultureInfo.InvariantCulture);
        Parallels = parallels.ToString(CultureInfo.InvariantCulture);
        MeLevel = meLevel.ToString(CultureInfo.InvariantCulture);
        TeLevel = teLevel.ToString(CultureInfo.InvariantCulture);
        Notes = notes ?? string.Empty;
        CharacterName = characterName ?? string.Empty;
    }

    /// <summary>Runs.</summary>
    [ObservableProperty]
    public partial string Runs { get; set; } = "1";

    /// <summary>Parallel lines.</summary>
    [ObservableProperty]
    public partial string Parallels { get; set; } = "1";

    /// <summary>Material efficiency.</summary>
    [ObservableProperty]
    public partial string MeLevel { get; set; } = "0";

    /// <summary>Time efficiency.</summary>
    [ObservableProperty]
    public partial string TeLevel { get; set; } = "0";

    /// <summary>Note.</summary>
    [ObservableProperty]
    public partial string Notes { get; set; } = string.Empty;

    /// <summary>Owning character.</summary>
    [ObservableProperty]
    public partial string CharacterName { get; set; } = string.Empty;

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Raised after a successful save so the host can close the dialog.</summary>
    public event EventHandler? Saved;

    /// <summary>Save the changes and recalculate.</summary>
    /// <remarks>Side effect: writes user.production_plans.</remarks>
    [RelayCommand]
    public void Save()
    {
        if (_command is null)
        {
            StatusText = "只读模式：无法保存。";
            return;
        }

        if (!TryPositive(Runs, out var runs))
        {
            StatusText = "轮数必须是正整数。";
            return;
        }

        if (!TryPositive(Parallels, out var parallels))
        {
            StatusText = "并行数必须是正整数。";
            return;
        }

        try
        {
            var result = _command.Apply(new EditPlanCommand(
                _planId,
                Runs: runs,
                Parallels: parallels,
                MeLevel: Clamp(MeLevel, MaxMe),
                TeLevel: Clamp(TeLevel, MaxTe),
                Notes: Notes,
                CharacterName: CharacterName));

            StatusText = result.Message;
            if (result.Ok)
            {
                _onSaved?.Invoke();
                Saved?.Invoke(this, EventArgs.Empty);
            }
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "保存失败：" + ex.Message;
        }
    }

    private static bool TryPositive(string text, out int value)
        => int.TryParse(text.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out value) && value > 0;

    /// <summary>Clamp a level into [0, max], treating junk as 0.</summary>
    /// <param name="text">Raw text.</param>
    /// <param name="max">Upper bound.</param>
    /// <returns>Clamped level.</returns>
    /// <remarks>
    /// Clamped rather than rejected because that is what v1's spin boxes did: typing 15 for
    /// ME silently became 10, and users already expect it.
    /// </remarks>
    private static int Clamp(string text, int max)
        => int.TryParse(text.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var value)
            ? Math.Clamp(value, 0, max)
            : 0;

    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}