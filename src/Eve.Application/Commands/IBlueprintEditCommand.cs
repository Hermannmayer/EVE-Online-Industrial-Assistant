namespace Eve.Application.Commands;

/// <summary>Outcome of a blueprint write.</summary>
/// <param name="Affected">Rows changed.</param>
/// <param name="Ok">Whether the operation succeeded.</param>
/// <param name="Message">User-facing detail; null when there is nothing to say.</param>
public sealed record BlueprintWriteResult(bool Ok, int Affected, string? Message = null);

/// <summary>Blueprint edit operations reachable from the blueprint library.</summary>
/// <remarks>
/// <para>
/// Every method writes <c>user.user_blueprints</c> and nothing else. The plan bindings that
/// reference a deleted row are cleaned in the same transaction -- leaving them behind
/// produces plans pointing at blueprints that no longer exist, which shows up as an empty
/// blueprint name rather than as an error.
/// </para>
/// </remarks>
public interface IBlueprintEditCommand
{
    /// <summary>Delete blueprint rows by primary key.</summary>
    /// <param name="ids">Row ids.</param>
    /// <returns>How many rows were removed.</returns>
    /// <remarks>Side effect: deletes from user.user_blueprints and clears plan references.</remarks>
    BlueprintWriteResult Delete(IReadOnlyList<long> ids);

    /// <summary>Move blueprint rows to another hangar.</summary>
    /// <param name="ids">Row ids.</param>
    /// <param name="hangarId">Destination hangar.</param>
    /// <returns>How many rows moved.</returns>
    /// <remarks>Side effect: writes user.user_blueprints.</remarks>
    BlueprintWriteResult MoveToHangar(IReadOnlyList<long> ids, long hangarId);

    /// <summary>Set the material and time efficiency of a blueprint row.</summary>
    /// <param name="ids">Row ids.</param>
    /// <param name="meLevel">Material efficiency, 0-10.</param>
    /// <param name="teLevel">Time efficiency, 0-20.</param>
    /// <returns>How many rows changed.</returns>
    /// <remarks>Side effect: writes user.user_blueprints.</remarks>
    BlueprintWriteResult SetLevels(IReadOnlyList<long> ids, int meLevel, int teLevel);

    /// <summary>Set the per-run cost of a blueprint row.</summary>
    /// <param name="ids">Row ids.</param>
    /// <param name="costPerRun">Cost in ISK.</param>
    /// <returns>How many rows changed.</returns>
    /// <remarks>Side effect: writes user.user_blueprints.</remarks>
    BlueprintWriteResult SetCostPerRun(IReadOnlyList<long> ids, double costPerRun);

    /// <summary>Set how many runs remain on a blueprint copy.</summary>
    /// <param name="ids">Row ids.</param>
    /// <param name="runs">Remaining runs.</param>
    /// <returns>How many rows changed.</returns>
    /// <remarks>Side effect: writes user.user_blueprints.</remarks>
    BlueprintWriteResult SetRuns(IReadOnlyList<long> ids, int runs);
}