using Eve.Domain.Industry;

namespace Eve.Application.Commands;

/// <summary>CRUD repository for <c>user.hangars</c> facility, tax and rig configurations.</summary>
public interface IHangarConfigRepository
{
    /// <summary>List all configured hangars ordered by id.</summary>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>All hangar configurations.</returns>
    Task<IReadOnlyList<HangarFacilityConfig>> ListAllAsync(CancellationToken ct = default);

    /// <summary>Get a single hangar configuration by id.</summary>
    /// <param name="id">Hangar id.</param>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>The configuration, or null if not found.</returns>
    Task<HangarFacilityConfig?> GetByIdAsync(long id, CancellationToken ct = default);

    /// <summary>Create a new hangar configuration and return its generated id.</summary>
    /// <param name="name">Hangar name.</param>
    /// <param name="notes">Optional notes.</param>
    /// <param name="solarSystemId">Solar system id, or null.</param>
    /// <param name="facilityType">Facility type key.</param>
    /// <param name="facilityTax">Facility tax fraction.</param>
    /// <param name="rigs">Rig list serialized to JSON.</param>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>Inserted hangar id.</returns>
    Task<long> CreateAsync(string name, string notes, int? solarSystemId, string facilityType, double facilityTax, IReadOnlyList<string> rigs, CancellationToken ct = default);

    /// <summary>Update an existing hangar configuration.</summary>
    /// <param name="config">Updated configuration.</param>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>A task representing the asynchronous operation.</returns>
    Task UpdateAsync(HangarFacilityConfig config, CancellationToken ct = default);

    /// <summary>Delete a hangar configuration by id.</summary>
    /// <param name="id">Hangar id.</param>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>A task representing the asynchronous operation.</returns>
    Task DeleteAsync(long id, CancellationToken ct = default);
}
