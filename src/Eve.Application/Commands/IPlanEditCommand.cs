using Eve.Domain.Plans;

namespace Eve.Application.Commands;

/// <summary>Fields the edit dialog may change.</summary>
/// <param name="PlanId">Plan id.</param>
/// <param name="Runs">Runs; null keeps the stored value.</param>
/// <param name="Parallels">Parallel lines; null keeps the stored value.</param>
/// <param name="MeLevel">Material efficiency; null keeps the stored value.</param>
/// <param name="TeLevel">Time efficiency; null keeps the stored value.</param>
/// <param name="Notes">Free-text note; null keeps the stored value.</param>
/// <param name="CharacterName">Owning character; null keeps the stored value.</param>
/// <param name="MatHangarId">Material hangar; null keeps the stored value.</param>
/// <param name="DepositHangarId">Output hangar; null keeps the stored value.</param>
/// <param name="DecryptorTypeId">Decryptor for invention; null keeps the stored value.</param>
/// <param name="SuccessRate">Invention success rate percent; null keeps the stored value.</param>
/// <param name="ResearchTargetLevel">Research target level; null keeps the stored value.</param>
public sealed record EditPlanCommand(
    long PlanId,
    int? Runs = null,
    int? Parallels = null,
    int? MeLevel = null,
    int? TeLevel = null,
    string? Notes = null,
    string? CharacterName = null,
    long? MatHangarId = null,
    long? DepositHangarId = null,
    int? DecryptorTypeId = null,
    double? SuccessRate = null,
    int? ResearchTargetLevel = null);

/// <summary>Outcome of editing a plan.</summary>
/// <param name="Ok">Whether the edit was applied.</param>
/// <param name="Message">User-facing explanation.</param>
/// <param name="Recalculated">Whether the derived columns were refreshed.</param>
/// <param name="RecalcReason">Why they were not, when applicable.</param>
/// <param name="Totals">Fresh totals when the recalculation succeeded.</param>
public sealed record EditPlanResult(
    bool Ok,
    string Message,
    bool Recalculated,
    string? RecalcReason = null,
    PlanTotals? Totals = null);

/// <summary>Edits a plan and refreshes its derived columns.</summary>
/// <remarks>
/// <para>
/// Editing runs, ME or TE without refreshing profit would leave the row self-contradictory:
/// "runs doubled but profit unchanged". The two are written together so a stored number
/// always matches the inputs it claims to be derived from.
/// </para>
/// <para>
/// When the recalculation cannot run (no recipe, no price), the field edit still applies
/// and the reason is reported. Refusing the whole edit because a price is missing would
/// block work the user can do without that price.
/// </para>
/// </remarks>
public interface IPlanEditCommand
{
    /// <summary>Apply an edit.</summary>
    /// <param name="command">Fields to change.</param>
    /// <returns>Outcome plus fresh totals when available.</returns>
    /// <remarks>Side effect: writes user.production_plans in one transaction.</remarks>
    EditPlanResult Apply(EditPlanCommand command);
}