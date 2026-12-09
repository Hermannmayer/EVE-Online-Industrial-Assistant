using Eve.Domain.Blueprints;

namespace Eve.Application.Commands;

/// <summary>One group of blueprints to sync into a hangar.</summary>
/// <param name="BlueprintTypeId">Blueprint type id.</param>
/// <param name="IsBpo">True for originals.</param>
/// <param name="MeLevel">ME level.</param>
/// <param name="TeLevel">TE level.</param>
/// <param name="ClipRuns">Per-copy run counts from the paste (originals contribute 0).</param>
/// <param name="ExistingRows">Rows already stored for this key.</param>
/// <param name="TargetQuantity">Final quantity in full-sync mode; ignored when incremental.</param>
public sealed record BlueprintSyncGroup(
    int BlueprintTypeId,
    bool IsBpo,
    int MeLevel,
    int TeLevel,
    IReadOnlyList<int> ClipRuns,
    IReadOnlyList<BlueprintRowSnapshot> ExistingRows,
    int TargetQuantity);

/// <summary>How a blueprint sync treats quantities.</summary>
public enum BlueprintSyncMode
{
    /// <summary>Full sync: the paste is the truth, quantities are added or removed to match.</summary>
    Full,

    /// <summary>Incremental: the paste only adds, nothing is ever removed.</summary>
    Incremental,
}

/// <summary>Outcome of a blueprint sync.</summary>
/// <param name="Added">Rows inserted.</param>
/// <param name="Updated">Rows whose runs or quantity changed.</param>
/// <param name="Removed">Rows deleted.</param>
/// <param name="Blocked">Rows kept because an active plan uses them.</param>
/// <param name="Message">User-facing summary.</param>
public sealed record BlueprintSyncResult(
    int Added,
    int Updated,
    int Removed,
    int Blocked,
    string Message);

/// <summary>Writes a blueprint sync into user.user_blueprints.</summary>
/// <remarks>
/// <para>
/// The matching and operation planning is <see cref="BlueprintSync.PlanGroupSync"/>;
/// this type only executes the operations. Re-planning here would let the preview and
/// the write disagree.
/// </para>
/// <para>
/// **A row used by an active plan is never deleted.** Deleting it would silently remove
/// the plan's blueprint binding, and the plan would then fail to start with no
/// explanation. Such rows are counted as blocked instead.
/// </para>
/// </remarks>
public interface IBlueprintSyncCommand
{
    /// <summary>Apply a sync.</summary>
    /// <param name="hangarId">Target hangar.</param>
    /// <param name="groups">Groups to sync.</param>
    /// <param name="mode">Full or incremental.</param>
    /// <returns>Counts plus a summary.</returns>
    /// <remarks>Side effect: writes user.user_blueprints in one transaction.</remarks>
    BlueprintSyncResult Apply(
        int hangarId,
        IReadOnlyList<BlueprintSyncGroup> groups,
        BlueprintSyncMode mode = BlueprintSyncMode.Full);
}