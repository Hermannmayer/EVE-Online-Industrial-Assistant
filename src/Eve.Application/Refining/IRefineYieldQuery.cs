namespace Eve.Application.Refining;

/// <summary>A refining rate and where it came from.</summary>
/// <param name="Yield">Proportion of the item recovered, 0-1.</param>
/// <param name="Source">Short explanation shown under the page.</param>
/// <param name="IsPlayerFacility">Whether a player structure's rate was used.</param>
public sealed record RefineYield(double Yield, string Source, bool IsPlayerFacility);

/// <summary>Refining rate from a character's skills and a hangar's structure.</summary>
/// <remarks>
/// <para>
/// The rate depends on both: skills raise it up to a cap, and only refinery structures
/// (Athanor, Tatara) beat the NPC station base. A manufacturing structure such as a
/// Raitaru **cannot reprocess at all**, so it falls back to the NPC rate and says so —
/// quietly reporting 50% would tell the user they can refine there.
/// </para>
/// <para>
/// The arithmetic is <c>MarketFormulas.CalcRefiningYield</c>, which mirrors v1; this type
/// only supplies inputs and words the result.
/// </para>
/// </remarks>
public interface IRefineYieldQuery
{
    /// <summary>Character names available for selection.</summary>
    /// <returns>Names in config order; empty when no config file exists.</returns>
    IReadOnlyList<string> Characters();

    /// <summary>Hangars available for selection.</summary>
    /// <returns>Hangar id and display name; empty when no hangars exist.</returns>
    IReadOnlyList<(long HangarId, string Name)> Hangars();

    /// <summary>Compute the rate for a character and a facility.</summary>
    /// <param name="characterName">Character; null or unknown means no skills.</param>
    /// <param name="hangarId">Hangar; null means an NPC station.</param>
    /// <returns>The rate and its source.</returns>
    RefineYield Compute(string? characterName, long? hangarId);
}