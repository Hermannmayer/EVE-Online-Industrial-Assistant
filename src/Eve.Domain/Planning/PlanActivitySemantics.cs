namespace Eve.Domain.Planning;

/// <summary>What <c>production_plans.product_type_id</c> actually holds.</summary>
/// <remarks>
/// <para>
/// The column is named for a product, but a plan stores **different things depending on
/// its activity**. Measured on this machine, all eight plans follow the rule exactly:
/// </para>
/// <list type="bullet">
/// <item><description><c>manufacturing</c> stores the **product** id: 26428 is
/// "Large Projectile Weapon Range Extender II", and its blueprint is 26429.</description></item>
/// <item><description><c>invention</c> stores the **blueprint** id: 26389 is
/// "Large Energy Locus Coordinator II Blueprint", and its product is 26388.</description></item>
/// </list>
/// <para>
/// Reading it as one or the other silently drops half the plans rather than failing. That
/// has already caused three separate defects on this project:
/// </para>
/// <list type="number">
/// <item><description>planned material usage resolved it as a blueprint id and reported
/// zero reserved materials;</description></item>
/// <item><description>stale-profit repricing priced the raw column, found no quote for any
/// invention plan, and reported "no current price, cannot judge" for plans worth hundreds
/// of millions;</description></item>
/// <item><description>the plan list joined only the product side, so every invention plan
/// silently fell back to a single-unit yield.</description></item>
/// </list>
/// <para>
/// Callers that need a product id must therefore resolve it: for a manufacturing plan the
/// column **is** the product id, and for anything else it is a blueprint id whose product
/// comes from <c>bp.blueprint_products</c>.
/// </para>
/// </remarks>
public static class PlanActivitySemantics
{
    /// <summary>The activity whose plan rows store a product id.</summary>
    public const string ManufacturingActivity = "manufacturing";

    /// <summary>Whether a plan with this activity stores a product id.</summary>
    /// <param name="activity">Plan activity, any casing.</param>
    /// <returns><see langword="true"/> when the type id refers to the product.</returns>
    /// <remarks>
    /// Every other activity (invention, copying, research) stores a blueprint id. The
    /// query is positive rather than negative so an unfamiliar activity falls to the
    /// safe side: the blueprint resolution also covers the manufacturing case, whereas
    /// assuming "product id" for an unknown activity finds nothing.
    /// </remarks>
    public static bool StoresProductTypeId(string? activity)
        => string.Equals(activity?.Trim(), ManufacturingActivity, StringComparison.OrdinalIgnoreCase);

    /// <summary>Whether a plan with this activity consumes materials at all.</summary>
    /// <param name="activity">Plan activity, any casing.</param>
    /// <returns><see langword="true"/> only for manufacturing.</returns>
    /// <remarks>
    /// An invention run consumes a blueprint and produces a blueprint; it has no bill of
    /// materials. Treating it as manufacturing prices a recipe the plan never uses.
    /// </remarks>
    public static bool ConsumesMaterials(string? activity) => StoresProductTypeId(activity);

    /// <summary>Capacity line a plan occupies: manufacturing, research or reaction.</summary>
    /// <param name="activity">Plan activity, any casing.</param>
    /// <returns><c>manufacturing</c>, <c>research</c> or <c>reaction</c>.</returns>
    /// <remarks>
    /// <para>
    /// Inductive activities share the research line, which is how the game's industry window
    /// groups them: copying and invention are science jobs, and ME/TE research is too. Only
    /// <c>reaction</c> and <c>manufacturing</c> get their own line.
    /// </para>
    /// <para>
    /// v1's <c>services/char_capacity.py :: capacity_line_for_category</c> uses the same rule
    /// and, importantly, the same fallback: an unfamiliar activity counts as manufacturing.
    /// Falling back to research instead would quietly move plans into a line the user has
    /// fewer slots for, and the plan would look started when it is not.
    /// </para>
    /// </remarks>
    public static string LineCategory(string? activity)
    {
        var value = activity?.Trim() ?? string.Empty;

        if (string.Equals(value, ReactionActivity, StringComparison.OrdinalIgnoreCase))
        {
            return ReactionActivity;
        }

        return ResearchActivities.Contains(value) ? ResearchLine : ManufacturingActivity;
    }

    /// <summary>Line name for research jobs (copying, invention, ME/TE research).</summary>
    public const string ResearchLine = "research";

    /// <summary>The reaction activity name.</summary>
    public const string ReactionActivity = "reaction";

    /// <summary>Activities that occupy the research line.</summary>
    /// <remarks>Compared case-insensitively by <see cref="LineCategory"/>.</remarks>
    public static IReadOnlySet<string> ResearchActivities { get; } =
        new HashSet<string>(
            [
                "copying",
                "invention",
                "research",
                "researching_material_efficiency",
                "researching_time_efficiency",
            ],
            StringComparer.OrdinalIgnoreCase);
}