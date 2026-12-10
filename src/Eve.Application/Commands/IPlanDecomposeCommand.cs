namespace Eve.Application.Commands;

/// <summary>Outcome of decomposing a parent plan into child plans.</summary>
/// <param name="Ok">Whether rows were written.</param>
/// <param name="Code">Stable machine-readable result code.</param>
/// <param name="Message">Human-readable explanation.</param>
/// <param name="CreatedPlanIds">Child plan ids, in creation order.</param>
public sealed record PlanDecomposeResult(
    bool Ok,
    string Code,
    string Message,
    IReadOnlyList<long> CreatedPlanIds)
{
    /// <summary>A successful result.</summary>
    /// <param name="code">Result code.</param>
    /// <param name="message">Explanation.</param>
    /// <param name="created">Created ids.</param>
    /// <returns>The result.</returns>
    public static PlanDecomposeResult Success(string code, string message, IReadOnlyList<long> created) =>
        new(true, code, message, created);

    /// <summary>A failed result.</summary>
    /// <param name="code">Result code.</param>
    /// <param name="message">Explanation.</param>
    /// <returns>The result.</returns>
    public static PlanDecomposeResult Fail(string code, string message) =>
        new(false, code, message, []);
}

/// <summary>Turn a parent plan's self-made components into child plans.</summary>
/// <remarks>
/// <para>
/// Runs in one transaction: a half-written decomposition leaves components that the parent's
/// delivery will not account for, and cleaning that up is manual work.
/// </para>
/// <para>
/// Refuses when the parent already has children. Whoever wants a different split deletes the
/// old children first -- silently creating a second set would double the component demand of
/// the same parent, which shows up much later as mysteriously doubled material needs.
/// </para>
/// </remarks>
public interface IPlanDecomposeCommand
{
    /// <summary>Create the child plans.</summary>
    /// <param name="parentPlanId">Plan to decompose.</param>
    /// <param name="selfMadeTypeIds">Components to build; empty uses every component that has a recipe.</param>
    /// <returns>The result.</returns>
    PlanDecomposeResult Decompose(long parentPlanId, IReadOnlyCollection<int>? selfMadeTypeIds = null);
}
