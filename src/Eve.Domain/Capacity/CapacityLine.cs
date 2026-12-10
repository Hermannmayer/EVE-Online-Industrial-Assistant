using Eve.Domain.Skills;

namespace Eve.Domain.Capacity;

/// <summary>The three kinds of industry line, in the order the usage panel shows them.</summary>
public static class CapacityLine
{
    /// <summary>Manufacturing lines, driven by Mass Production and Advanced Mass Production.</summary>
    public const string Manufacturing = "manufacturing";

    /// <summary>Science lines, driven by Laboratory Operation and Advanced Laboratory Operation.</summary>
    public const string Research = "research";

    /// <summary>Reaction lines, driven by Mass Reactions and Advanced Mass Reactions.</summary>
    public const string Reaction = "reaction";

    /// <summary>Display order: manufacturing, research, reaction.</summary>
    public static readonly string[] All = [Manufacturing, Research, Reaction];

    /// <summary>Skill pair that raises each line type's cap.</summary>
    private static readonly Dictionary<string, (string First, string Second)> Skills = new(StringComparer.Ordinal)
    {
        [Manufacturing] = (SkillKeys.AdvancedMassProduction, SkillKeys.MassProduction),
        [Research] = (SkillKeys.LaboratoryOperation, SkillKeys.AdvancedLaboratoryOperation),
        [Reaction] = (SkillKeys.MassReactions, SkillKeys.AdvancedMassReactions),
    };

    /// <summary>Line type a plan category occupies.</summary>
    /// <param name="category">Plan category, e.g. <c>copying</c>.</param>
    /// <returns>The line type.</returns>
    /// <remarks>
    /// Copying, invention and ME/TE research all run in a laboratory, so they all take a
    /// research line. Anything unrecognised is treated as manufacturing: guessing
    /// "research" for an unknown category would quietly under-report the busiest lines.
    /// </remarks>
    public static string ForCategory(string? category)
    {
        if (string.Equals(category, "copying", StringComparison.OrdinalIgnoreCase)
            || string.Equals(category, "invention", StringComparison.OrdinalIgnoreCase))
        {
            return Research;
        }

        return string.Equals(category, Reaction, StringComparison.OrdinalIgnoreCase)
            ? Reaction
            : Manufacturing;
    }

    /// <summary>Chinese label shown on the usage panel.</summary>
    /// <param name="line">Line type.</param>
    /// <returns>The label.</returns>
    public static string Label(string line) => line switch
    {
        Research => "科研",
        Reaction => "反应",
        Manufacturing => "制造",
        _ => line,
    };

    /// <summary>Maximum lines of one type for a character.</summary>
    /// <param name="line">Line type.</param>
    /// <param name="skills">Skill name to level.</param>
    /// <returns>1 + both skill levels; 1 when untrained; 11 at level 5 in both.</returns>
    /// <remarks>
    /// The base line is always there: a character with no skills can still run one job.
    /// Unknown line types also return 1 so a typo cannot produce a cap of zero, which
    /// would make the panel claim every line is over capacity.
    /// </remarks>
    public static int MaxLines(string line, IReadOnlyDictionary<string, int>? skills)
    {
        if (skills is null || !Skills.TryGetValue(line, out var pair))
        {
            return 1;
        }

        return 1 + Math.Max(0, Level(skills, pair.First)) + Math.Max(0, Level(skills, pair.Second));
    }

    private static int Level(IReadOnlyDictionary<string, int> skills, string key)
        => skills.TryGetValue(key, out var level) ? level : 0;
}