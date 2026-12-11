namespace Eve.Application.Queries;

/// <summary>Manufacturing, science and reaction slot usage and capacity for one character.</summary>
/// <param name="CharacterName">Character name.</param>
/// <param name="ManufacturingUsed">Active manufacturing slots.</param>
/// <param name="ManufacturingMax">Maximum manufacturing slots.</param>
/// <param name="ScienceUsed">Active science slots.</param>
/// <param name="ScienceMax">Maximum science slots.</param>
/// <param name="ReactionUsed">Active reaction slots.</param>
/// <param name="ReactionMax">Maximum reaction slots.</param>
public sealed record CharacterLineCapacity(
    string CharacterName,
    int ManufacturingUsed,
    int ManufacturingMax,
    int ScienceUsed,
    int ScienceMax,
    int ReactionUsed,
    int ReactionMax);

/// <summary>Queries per-character industry line capacity and active slot usage.</summary>
public interface ILineCapacityQuery
{
    /// <summary>Return slot usage and limits for all known characters.</summary>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>Character line capacities.</returns>
    Task<IReadOnlyList<CharacterLineCapacity>> GetAllAsync(CancellationToken ct = default);
}
