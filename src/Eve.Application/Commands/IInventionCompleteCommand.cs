namespace Eve.Application.Commands;

/// <summary>Outcome of recording an invention run's result.</summary>
/// <param name="Ok">Whether anything was written.</param>
/// <param name="Code">Stable machine-readable result code.</param>
/// <param name="Message">Human-readable explanation.</param>
/// <param name="CreatedBlueprintIds">Newly written BPC row ids.</param>
public sealed record InventionCompleteResult(
    bool Ok,
    string Code,
    string Message,
    IReadOnlyList<long> CreatedBlueprintIds)
{
    /// <summary>A successful result.</summary>
    /// <param name="code">Result code.</param>
    /// <param name="message">Explanation.</param>
    /// <param name="created">Written ids.</param>
    /// <returns>The result.</returns>
    public static InventionCompleteResult Success(string code, string message, IReadOnlyList<long> created) =>
        new(true, code, message, created);

    /// <summary>A failed result.</summary>
    /// <param name="code">Result code.</param>
    /// <param name="message">Explanation.</param>
    /// <returns>The result.</returns>
    public static InventionCompleteResult Fail(string code, string message) =>
        new(false, code, message, []);
}

/// <summary>Record an invention plan's real outcome and write the resulting BPCs.</summary>
/// <remarks>
/// <para>
/// The success count is supplied by the caller rather than drawn from the plan's success rate.
/// The plan stores a rate, not an outcome: rolling the dice inside this command would write
/// blueprints the user does not have, and re-running it would write different ones.
/// </para>
/// <para>
/// Runs per copy, ME and TE are parameters for the same reason -- they come from the
/// decryptor and the game's result, and hard-coding the "usual" T2 values here would quietly
/// give every invention the same result regardless of what the player actually used.
/// </para>
/// <para>
/// One row per successful copy, quantity 1: they are separate physical blueprints in the
/// hangar, expire separately, and are consumed separately by plans.
/// </para>
/// </remarks>
public interface IInventionCompleteCommand
{
    /// <summary>Write the copies and close the plan.</summary>
    /// <param name="planId">Invention plan.</param>
    /// <param name="successes">How many attempts actually succeeded; 0 is legal and still closes the plan.</param>
    /// <param name="runsPerCopy">Runs on each resulting BPC; at least 1.</param>
    /// <param name="meLevel">Material efficiency of the resulting BPC; 0-10.</param>
    /// <param name="teLevel">Time efficiency of the resulting BPC; 0-20.</param>
    /// <param name="hangarId">Hangar for the copies; null uses the plan's product hangar.</param>
    /// <returns>The result.</returns>
    InventionCompleteResult Complete(
        long planId,
        int successes,
        int runsPerCopy,
        int meLevel,
        int teLevel,
        long? hangarId = null);
}
