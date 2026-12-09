using Eve.Domain.Blueprints;

namespace Eve.Application.Queries;

/// <summary>A pasted blueprint row resolved against the database.</summary>
/// <param name="BlueprintTypeId">Resolved blueprint type id.</param>
/// <param name="Name">Display name.</param>
/// <param name="MaterialEfficiency">ME level.</param>
/// <param name="TimeEfficiency">TE level.</param>
/// <param name="Runs">Runs (0 for originals).</param>
/// <param name="IsBpo">True for an original.</param>
/// <param name="Quantity">How many identical entries the paste contained.</param>
public sealed record ResolvedBlueprint(
    int BlueprintTypeId,
    string Name,
    int MaterialEfficiency,
    int TimeEfficiency,
    int Runs,
    bool IsBpo,
    int Quantity);

/// <summary>Result of resolving a pasted blueprint list.</summary>
/// <param name="Rows">Resolved blueprints, grouped by identical attributes.</param>
/// <param name="MaterialRows">Rows that turned out to be materials, not blueprints.</param>
/// <param name="UnresolvedRows">Rows that look valid but match no blueprint.</param>
/// <param name="MalformedRows">Rows that were not a blueprint line at all.</param>
/// <remarks>
/// The three rejected counts are reported separately because they mean different things
/// to the user: materials are expected noise from copying the whole hangar, malformed
/// rows are a format problem, and **unresolved rows are the dangerous ones** -- they are
/// real blueprints the app just cannot name, and a full sync would treat the matching
/// stored blueprints as absent and propose deleting them.
/// </remarks>
public sealed record BlueprintPasteResolution(
    IReadOnlyList<ResolvedBlueprint> Rows,
    int MaterialRows,
    int UnresolvedRows,
    int MalformedRows);

/// <summary>Resolves a pasted blueprint list against the blueprint database.</summary>
/// <remarks>
/// Parsing is <see cref="BlueprintPasteParser"/>; this type only looks names up, because
/// the domain layer has no database access.
/// </remarks>
public interface IBlueprintPasteQuery
{
    /// <summary>Resolve pasted text.</summary>
    /// <param name="raw">Clipboard text.</param>
    /// <returns>Resolved rows plus counts of what was rejected and why.</returns>
    /// <remarks>Read-only, no side effects.</remarks>
    BlueprintPasteResolution Resolve(string? raw);
}