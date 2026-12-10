using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Domain.Formulas;

namespace Eve.Infrastructure.Skills;

/// <summary>A character's skill levels plus the standings used for fee rates.</summary>
/// <param name="Name">Character name.</param>
/// <param name="Skills">Skill name to level (v1's char_config.json keys are localized names).</param>
/// <param name="FactionStanding">Faction standing at the pricing hub.</param>
/// <param name="CorpStanding">Corporation standing at the pricing hub.</param>
public sealed record CharacterConfig(
    string Name,
    IReadOnlyDictionary<string, int> Skills,
    double FactionStanding,
    double CorpStanding)
{
    /// <summary>An empty config: no skills, no standings.</summary>
    /// <remarks>
    /// Used when the file or character is missing. Every skill reads as level 0,
    /// which makes the fee estimate pessimistic rather than optimistic -- the safe
    /// direction, since an under-estimated fee inflates every profit figure.
    /// </remarks>
    public static CharacterConfig Empty { get; } = new(
        string.Empty,
        new Dictionary<string, int>(StringComparer.Ordinal),
        0,
        0);

    /// <summary>Combined sales tax plus broker fee percent.</summary>
    /// <returns>Fee percent.</returns>
    /// <remarks>
    /// Delegates to <see cref="MarketFormulas"/> rather than re-deriving the formula:
    /// that implementation is already aligned with v1, including its floating-point
    /// ordering, and a second copy would drift.
    /// </remarks>
    public double TotalFeeRate()
    {
        var market = new Dictionary<string, double>(StringComparer.Ordinal)
        {
            ["faction_standing"] = FactionStanding,
            ["corp_standing"] = CorpStanding,
        };

        return MarketFormulas.CalcSalesTaxRate(Skills)
            + MarketFormulas.CalcBrokerRate(Skills, market);
    }
}

/// <summary>Reads character configuration from v1's <c>char_config.json</c>.</summary>
/// <remarks>
/// <para>
/// The file, not the database, is the source of truth for fee-relevant skills: v1
/// stores them there and its <c>user_skills</c> table only carries production skills.
/// Reading the wrong one would silently value every trade skill at zero.
/// </para>
/// <para>
/// Missing or malformed data yields <see cref="CharacterConfig.Empty"/> instead of
/// throwing: a broken config must not make the plan page unopenable.
/// </para>
/// </remarks>
public sealed class CharConfigReader
{
    private readonly string _path;

    /// <summary>Create the reader.</summary>
    /// <param name="path">Path to char_config.json.</param>
    public CharConfigReader(string path) => _path = path;

    /// <summary>Load the configuration for a character.</summary>
    /// <param name="characterName">Character name; null means the file's <c>current</c> entry.</param>
    /// <param name="hubKey">Market hub key for standings (jita/amarr/...); null means jita.</param>
    /// <returns>Configuration; <see cref="CharacterConfig.Empty"/> when unavailable.</returns>
    /// <remarks>Reads the file; no side effects.</remarks>
    public CharacterConfig Load(string? characterName = null, string? hubKey = null)
    {
        try
        {
            if (!File.Exists(_path))
            {
                return CharacterConfig.Empty;
            }

            var root = JsonNode.Parse(File.ReadAllText(_path)) as JsonObject;
            if (root?["characters"] is not JsonObject characters)
            {
                return CharacterConfig.Empty;
            }

            var name = characterName;
            if (string.IsNullOrWhiteSpace(name))
            {
                name = root["current"]?.GetValue<string>();
            }

            if (string.IsNullOrWhiteSpace(name) || characters[name] is not JsonObject config)
            {
                return CharacterConfig.Empty;
            }

            var skills = new Dictionary<string, int>(StringComparer.Ordinal);
            if (config["skills"] is JsonObject skillNode)
            {
                foreach (var property in skillNode)
                {
                    if (property.Value is not null && int.TryParse(
                        property.Value.ToJsonString(),
                        System.Globalization.NumberStyles.Integer,
                        System.Globalization.CultureInfo.InvariantCulture,
                        out var level))
                    {
                        skills[property.Key] = level;
                    }
                }
            }

            var (faction, corp) = ReadStandings(config, hubKey ?? "jita");
            return new CharacterConfig(name, skills, faction, corp);
        }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
        {
            return CharacterConfig.Empty;
        }
    }

    /// <summary>Every character name registered in the config file.</summary>
    /// <returns>Names in file order; empty when the file or the section is missing.</returns>
    /// <remarks>
    /// Needed so the capacity panel can list characters that currently have nothing queued.
    /// Showing only characters with plans would hide the spare capacity of everyone else,
    /// which is exactly what the panel exists to show.
    /// </remarks>
    public IReadOnlyList<string> ListCharacters()
    {
        try
        {
            if (!File.Exists(_path))
            {
                return [];
            }

            var root = JsonNode.Parse(File.ReadAllText(_path)) as JsonObject;
            if (root?["characters"] is not JsonObject characters)
            {
                return [];
            }

            return [.. characters.Select(property => property.Key)];
        }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
        {
            return [];
        }
    }

    private static (double Faction, double Corp) ReadStandings(JsonObject config, string hubKey)
    {
        if (config["market"] is not JsonObject market
            || market[hubKey] is not JsonObject hub)
        {
            return (0, 0);
        }

        return (Number(hub, "faction_standing"), Number(hub, "corp_standing"));
    }

    private static double Number(JsonObject node, string key)
        => node[key] is JsonValue value && value.TryGetValue<double>(out var number) ? number : 0;
}