using System.Globalization;

namespace Eve.Domain.Blueprints;

/// <summary>One blueprint row parsed from the in-game clipboard.</summary>
/// <param name="Name">The name as pasted (trailing asterisk stripped).</param>
/// <param name="MaterialEfficiency">ME level.</param>
/// <param name="TimeEfficiency">TE level.</param>
/// <param name="Runs">Runs after normalisation (0 for originals).</param>
/// <param name="IsBpo">True for an original.</param>
public readonly record struct PastedBlueprint(
    string Name,
    int MaterialEfficiency,
    int TimeEfficiency,
    int Runs,
    bool IsBpo);

/// <summary>Result of parsing a blueprint paste.</summary>
/// <param name="Rows">Structurally valid rows, in paste order.</param>
/// <param name="Malformed">Lines that were not a blueprint row at all.</param>
public sealed record BlueprintPasteResult(
    IReadOnlyList<PastedBlueprint> Rows,
    int Malformed);

/// <summary>Parses the blueprint clipboard copy.</summary>
/// <remarks>
/// <para>
/// The game copies a blueprint list as tab-separated lines:
/// <c>name&#9;ME&#9;TE&#9;runs&#9;original-or-copy</c>. Copying the whole hangar also
/// picks up non-blueprint items, which is why the caller still has to filter by name.
/// </para>
/// <para>
/// **Normalisation is delegated to <see cref="BlueprintSync.NormalizeClipboardAttr"/>**
/// rather than repeated here: an original stores runs = -1 in the game, and the sync
/// logic already depends on "original implies runs 0" holding everywhere. A second
/// copy of that rule would let paste and sync disagree.
/// </para>
/// <para>
/// Pure: no database, no clipboard. Name resolution happens in the caller.
/// </para>
/// </remarks>
public static class BlueprintPasteParser
{
    /// <summary>Parse a pasted blueprint list.</summary>
    /// <param name="raw">Clipboard text.</param>
    /// <returns>Parsed rows plus a count of unusable lines.</returns>
    public static BlueprintPasteResult Parse(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw))
        {
            return new BlueprintPasteResult([], 0);
        }

        var rows = new List<PastedBlueprint>();
        var malformed = 0;

        foreach (var line in raw.Split('\n'))
        {
            if (string.IsNullOrWhiteSpace(line))
            {
                continue;
            }

            var columns = line.Split('\t');
            if (columns.Length < 5)
            {
                malformed++;
                continue;
            }

            // The client appends an asterisk to names; it is not part of the name.
            var name = columns[0].Trim().TrimEnd('*').Trim();
            if (name.Length == 0)
            {
                malformed++;
                continue;
            }

            if (!int.TryParse(columns[1].Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var me)
                || !int.TryParse(columns[2].Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var te)
                || !int.TryParse(columns[3].Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var runsRaw))
            {
                malformed++;
                continue;
            }

            var (isBpo, runs) = BlueprintSync.NormalizeClipboardAttr(columns[4], runsRaw);
            rows.Add(new PastedBlueprint(name, me, te, runs, isBpo));
        }

        return new BlueprintPasteResult(rows, malformed);
    }
}