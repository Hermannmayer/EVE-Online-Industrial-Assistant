using Eve.Application.Queries;
using Eve.Infrastructure.Data;
using Eve.Infrastructure.Skills;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>Computes per-character line limits from <see cref="CharConfigReader"/> and active slot counts from <c>user.production_plans</c>.</summary>
/// <param name="database">Connection factory.</param>
/// <param name="charConfig">Optional character config reader.</param>
public sealed class SqliteLineCapacityQuery(EveDatabase database, CharConfigReader? charConfig = null) : ILineCapacityQuery
{
    /// <inheritdoc />
    public Task<IReadOnlyList<CharacterLineCapacity>> GetAllAsync(CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();

        var usage = LoadActiveUsage();
        var names = new List<string>();
        var seen = new HashSet<string>(StringComparer.Ordinal);

        if (charConfig is not null)
        {
            foreach (var name in charConfig.ListCharacters())
            {
                if (!string.IsNullOrWhiteSpace(name) && seen.Add(name))
                {
                    names.Add(name);
                }
            }
        }

        foreach (var name in usage.Keys)
        {
            if (!string.IsNullOrWhiteSpace(name) && seen.Add(name))
            {
                names.Add(name);
            }
        }

        var result = new List<CharacterLineCapacity>(names.Count);
        foreach (var name in names)
        {
            var skills = charConfig?.Load(name).Skills ?? new Dictionary<string, int>(StringComparer.Ordinal);
            var mfgMax = 1 + SkillLevel(skills, "Mass Production", "批量生产")
                           + SkillLevel(skills, "Advanced Mass Production", "高级批量生产");
            var sciMax = 1 + SkillLevel(skills, "Laboratory Operation", "实验室运作")
                           + SkillLevel(skills, "Advanced Laboratory Operation", "高级实验室运作");
            var rxnMax = 1 + SkillLevel(skills, "Reactions", "反应")
                           + SkillLevel(skills, "Mass Reactions", "批量反应")
                           + SkillLevel(skills, "Advanced Mass Reactions", "高级批量反应");

            var (mfgUsed, sciUsed, rxnUsed) = usage.TryGetValue(name, out var counts) ? counts : (0, 0, 0);
            result.Add(new CharacterLineCapacity(name, mfgUsed, mfgMax, sciUsed, sciMax, rxnUsed, rxnMax));
        }

        return Task.FromResult<IReadOnlyList<CharacterLineCapacity>>(result);
    }

    private Dictionary<string, (int Mfg, int Sci, int Rxn)> LoadActiveUsage()
    {
        var counts = new Dictionary<string, (int Mfg, int Sci, int Rxn)>(StringComparer.Ordinal);
        try
        {
            using var scope = database.AcquireReadOnly(DatabaseAlias.User);
            using var command = scope.CreateCommand(
                "SELECT COALESCE(char_name, ''), COALESCE(activity, 'manufacturing'), COUNT(*) " +
                "FROM user.production_plans " +
                "WHERE status IN ('running', 'in_progress', 'ready') " +
                "GROUP BY COALESCE(char_name, ''), COALESCE(activity, 'manufacturing')");
            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var name = reader.GetString(0);
                var activity = reader.GetString(1);
                var count = reader.GetInt32(2);
                if (string.IsNullOrWhiteSpace(name))
                {
                    continue;
                }

                counts.TryGetValue(name, out var cur);
                counts[name] = activity.ToLowerInvariant() switch
                {
                    "reaction" => (cur.Mfg, cur.Sci, cur.Rxn + count),
                    "copying" or "invention" or "me_research" or "te_research" or "research" => (cur.Mfg, cur.Sci + count, cur.Rxn),
                    _ => (cur.Mfg + count, cur.Sci, cur.Rxn),
                };
            }
        }
        catch (SqliteException)
        {
            // Return empty usage if user.production_plans is not yet populated.
        }

        return counts;
    }

    private static int SkillLevel(IReadOnlyDictionary<string, int> skills, string englishKey, string chineseKey)
    {
        if (skills.TryGetValue(englishKey, out var level))
        {
            return Math.Clamp(level, 0, 5);
        }

        return skills.TryGetValue(chineseKey, out level) ? Math.Clamp(level, 0, 5) : 0;
    }
}
