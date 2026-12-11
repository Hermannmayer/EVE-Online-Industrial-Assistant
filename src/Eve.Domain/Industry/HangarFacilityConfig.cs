namespace Eve.Domain.Industry;

/// <summary>Persistent facility, tax and rig configuration for a user hangar.</summary>
/// <param name="Id">Hangar primary key (<c>user.hangars.id</c>).</param>
/// <param name="Name">Hangar display name.</param>
/// <param name="Notes">Optional user notes.</param>
/// <param name="SolarSystemId">Solar system id where the facility is located, or null if unset.</param>
/// <param name="FacilityType">Facility kind key (e.g. <c>npc</c>, <c>raitaru</c>, <c>azbel</c>, <c>sotiyo</c>).</param>
/// <param name="FacilityTax">Facility tax rate as a fraction (e.g. 0.0025 or 0.01).</param>
/// <param name="Rigs">Installed rig identifiers/names serialized as JSON array in <c>user.hangars.rigs</c>.</param>
public sealed record HangarFacilityConfig(
    long Id,
    string Name,
    string Notes,
    int? SolarSystemId,
    string FacilityType,
    double FacilityTax,
    IReadOnlyList<string> Rigs);
