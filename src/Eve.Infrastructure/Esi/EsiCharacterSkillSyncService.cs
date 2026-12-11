using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.Json.Serialization;
using Eve.Application.Esi;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Esi;

/// <summary>Synchronizes a character's ESI skills into local <c>char_config.json</c> and <c>user.user_skills</c>.</summary>
public sealed class EsiCharacterSkillSyncService : ICharacterSkillSyncService
{
    private const string SkillsScopeHint = "esi-skills.read_skills.v1";

    private static readonly JsonSerializerOptions WriteJsonOptions = new()
    {
        WriteIndented = true,
    };

    private readonly IEsiSession _session;
    private readonly EveDatabase _database;
    private readonly AppPaths _paths;
    private readonly IEsiTokenStore? _tokenStore;

    /// <summary>Creates the skill sync service.</summary>
    /// <param name="session">Authenticated ESI session with automatic token refresh.</param>
    /// <param name="database">Database connection factory.</param>
    /// <param name="paths">Application data paths.</param>
    /// <param name="tokenStore">Optional token store used to resolve character name.</param>
    public EsiCharacterSkillSyncService(
        IEsiSession session,
        EveDatabase database,
        AppPaths paths,
        IEsiTokenStore? tokenStore = null)
    {
        ArgumentNullException.ThrowIfNull(session);
        ArgumentNullException.ThrowIfNull(database);
        ArgumentNullException.ThrowIfNull(paths);
        _session = session;
        _database = database;
        _paths = paths;
        _tokenStore = tokenStore;
    }

    /// <inheritdoc />
    public async Task<SkillSyncResult> SyncCharacterSkillsAsync(int characterId, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();

        var response = await _session.GetAsync<EsiSkillsResponse>(
            characterId,
            $"characters/{characterId.ToString(CultureInfo.InvariantCulture)}/skills/",
            SkillsScopeHint,
            ct).ConfigureAwait(false);

        var skills = response?.Skills ?? [];
        var totalSp = response?.TotalSp ?? 0L;
        var syncedAt = DateTimeOffset.UtcNow;

        var characterName = await ResolveCharacterNameAsync(characterId, ct).ConfigureAwait(false);
        var skillNames = LoadSkillNames(skills);

        PersistToCharConfig(characterName, skills, skillNames);
        PersistToUserDatabase(skills, skillNames);

        return new SkillSyncResult(characterId, skills.Count, totalSp, syncedAt);
    }

    private async Task<string> ResolveCharacterNameAsync(int characterId, CancellationToken ct)
    {
        if (_tokenStore is not null)
        {
            var tokens = await _tokenStore.ListAsync(ct).ConfigureAwait(false);
            foreach (var token in tokens)
            {
                if (token.CharacterId == characterId && !string.IsNullOrWhiteSpace(token.CharacterName))
                {
                    return token.CharacterName;
                }
            }
        }

        return characterId.ToString(CultureInfo.InvariantCulture);
    }

    private Dictionary<int, string> LoadSkillNames(IReadOnlyList<EsiSkillEntry> skills)
    {
        var result = new Dictionary<int, string>();
        if (skills.Count == 0)
        {
            return result;
        }

        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);
            using var cmd = scope.CreateCommand("SELECT typeName FROM ref.types WHERE typeID = $id LIMIT 1");
            var idParam = cmd.Parameters.Add("$id", SqliteType.Integer);

            foreach (var skill in skills)
            {
                idParam.Value = skill.SkillId;
                var name = cmd.ExecuteScalar() as string;
                if (!string.IsNullOrWhiteSpace(name))
                {
                    result[skill.SkillId] = name;
                }
            }
        }
        catch (SqliteException)
        {
            // Reference database may not be present in test/uninitialized environments.
        }

        return result;
    }

    private void PersistToCharConfig(
        string characterName,
        IReadOnlyList<EsiSkillEntry> skills,
        IReadOnlyDictionary<int, string> skillNames)
    {
        var charConfigPath = Path.Combine(_paths.DataRoot, "data", "char_config.json");
        var dir = Path.GetDirectoryName(charConfigPath);
        if (!string.IsNullOrEmpty(dir))
        {
            Directory.CreateDirectory(dir);
        }

        JsonObject root;
        if (File.Exists(charConfigPath))
        {
            try
            {
                root = JsonNode.Parse(File.ReadAllText(charConfigPath)) as JsonObject ?? new JsonObject();
            }
            catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
            {
                root = new JsonObject();
            }
        }
        else
        {
            root = new JsonObject();
        }

        if (root["characters"] is not JsonObject characters)
        {
            characters = new JsonObject();
            root["characters"] = characters;
        }

        if (characters[characterName] is not JsonObject charNode)
        {
            charNode = new JsonObject();
            characters[characterName] = charNode;
        }

        if (charNode["skills"] is not JsonObject skillNode)
        {
            skillNode = new JsonObject();
            charNode["skills"] = skillNode;
        }

        foreach (var entry in skills)
        {
            var key = skillNames.TryGetValue(entry.SkillId, out var name)
                ? name
                : entry.SkillId.ToString(CultureInfo.InvariantCulture);
            skillNode[key] = entry.ActiveSkillLevel;
        }

        root["current"] ??= characterName;
        File.WriteAllText(charConfigPath, root.ToJsonString(WriteJsonOptions));
    }

    private void PersistToUserDatabase(
        IReadOnlyList<EsiSkillEntry> skills,
        IReadOnlyDictionary<int, string> skillNames)
    {
        if (skills.Count == 0)
        {
            return;
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var cmd = scope.CreateCommand("""
                INSERT INTO user.user_skills (skill_id, skill_name, level, updated_at)
                VALUES ($id, $name, $level, $updated)
                ON CONFLICT(skill_id) DO UPDATE SET
                    skill_name = excluded.skill_name,
                    level = excluded.level,
                    updated_at = excluded.updated_at
                """);
            var idParam = cmd.Parameters.Add("$id", SqliteType.Integer);
            var nameParam = cmd.Parameters.Add("$name", SqliteType.Text);
            var levelParam = cmd.Parameters.Add("$level", SqliteType.Integer);
            var updatedParam = cmd.Parameters.Add("$updated", SqliteType.Text);
            updatedParam.Value = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture);

            foreach (var entry in skills)
            {
                idParam.Value = entry.SkillId;
                nameParam.Value = skillNames.TryGetValue(entry.SkillId, out var name)
                    ? name
                    : $"Skill #{entry.SkillId.ToString(CultureInfo.InvariantCulture)}";
                levelParam.Value = entry.ActiveSkillLevel;
                cmd.ExecuteNonQuery();
            }

            scope.Commit();
        }
        catch (SqliteException)
        {
            // user_skills schema may differ or not exist in isolated test runs; char_config.json is primary.
        }
    }

    private sealed record EsiSkillsResponse(
        [property: JsonPropertyName("skills")] List<EsiSkillEntry>? Skills,
        [property: JsonPropertyName("total_sp")] long TotalSp);

    private sealed record EsiSkillEntry(
        [property: JsonPropertyName("skill_id")] int SkillId,
        [property: JsonPropertyName("active_skill_level")] int ActiveSkillLevel,
        [property: JsonPropertyName("trained_skill_level")] int TrainedSkillLevel,
        [property: JsonPropertyName("skillpoints_in_skill")] long SkillpointsInSkill);
}
