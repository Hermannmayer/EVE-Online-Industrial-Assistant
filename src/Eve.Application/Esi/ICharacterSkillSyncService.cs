namespace Eve.Application.Esi;

/// <summary>Result of synchronizing a character's skills from ESI.</summary>
/// <param name="CharacterId">EVE character ID.</param>
/// <param name="SkillCount">Number of skills returned by ESI.</param>
/// <param name="TotalSp">Total skill points reported by ESI.</param>
/// <param name="SyncedAt">UTC timestamp when the sync completed.</param>
public sealed record SkillSyncResult(int CharacterId, int SkillCount, long TotalSp, DateTimeOffset SyncedAt);

/// <summary>Synchronizes a character's trained skills from ESI into local character configuration.</summary>
public interface ICharacterSkillSyncService
{
    /// <summary>Fetches skills for <paramref name="characterId"/> from ESI and persists them locally.</summary>
    /// <param name="characterId">EVE character ID.</param>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>Summary of the synchronized skills.</returns>
    Task<SkillSyncResult> SyncCharacterSkillsAsync(int characterId, CancellationToken ct = default);
}
