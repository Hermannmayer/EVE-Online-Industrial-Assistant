namespace Eve.Application.Commands;

/// <summary>One child plan a decomposition would create.</summary>
/// <param name="MaterialTypeId">Component to build instead of buying.</param>
/// <param name="Name">Component name.</param>
/// <param name="NeededQuantity">How many units the parent needs.</param>
/// <param name="OutputPerRun">How many units the component's blueprint makes per run.</param>
/// <param name="Runs">Runs needed to cover <paramref name="NeededQuantity"/>.</param>
/// <param name="HasBlueprint">Whether a blueprint for this component was found.</param>
public sealed record DecomposeChildPreview(
    int MaterialTypeId,
    string Name,
    long NeededQuantity,
    int OutputPerRun,
    int Runs,
    bool HasBlueprint);

/// <summary>What decomposing a parent plan into self-made children would produce.</summary>
/// <param name="ParentPlanId">Parent plan.</param>
/// <param name="ParentName">Parent product name.</param>
/// <param name="ParentTypeId">Parent product type id.</param>
/// <param name="Children">Child plans, parents first in material order.</param>
/// <param name="Notes">Why something could not be decomposed.</param>
public sealed record DecomposePreview(
    long ParentPlanId,
    string ParentName,
    int ParentTypeId,
    IReadOnlyList<DecomposeChildPreview> Children,
    IReadOnlyList<string> Notes)
{
    /// <summary>Total runs across every child.</summary>
    public int TotalRuns => Children.Sum(child => child.Runs);
}

/// <summary>Preview what a parent plan would decompose into.</summary>
/// <remarks>
/// <para>
/// Read-only on purpose. Writing the children needs a 49-column insert per row, and a
/// half-finished write path that leaves garbage plans behind is worse than none: the plan
/// table would fill with rows nobody asked for and deleting them is manual work.
/// </para>
/// <para>
/// The numbers here are the ones the write path would use, so the dialog can show "this will
/// create N plans, M runs in total" before anything is written.
/// </para>
/// </remarks>
public interface IPlanDecomposePreviewQuery
{
    /// <summary>Compute the child plans.</summary>
    /// <param name="parentPlanId">Plan to decompose.</param>
    /// <param name="selfMadeTypeIds">Components to build rather than buy; empty means all that have a blueprint.</param>
    /// <returns>The preview; never null.</returns>
    DecomposePreview Preview(long parentPlanId, IReadOnlyCollection<int>? selfMadeTypeIds = null);
}
