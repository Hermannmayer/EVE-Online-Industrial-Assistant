namespace Eve.Application.Rigs;

/// <summary>One structure rig and the bonuses it grants.</summary>
/// <param name="TypeId">Rig type id, the value the hangar configuration stores.</param>
/// <param name="Name">Display name (Chinese when the item table has one).</param>
/// <param name="MaterialBonus">Material bonus as a percentage, e.g. -2.0 for -2%.</param>
/// <param name="TimeBonus">Time bonus as a percentage, e.g. -20.0 for -20%.</param>
public sealed record RigBonus(int TypeId, string Name, double MaterialBonus, double TimeBonus);

/// <summary>Structure rigs available to a hangar configuration.</summary>
/// <remarks>
/// <para>
/// Read-only, and deliberately not filtered down to "rigs the user owns": the configuration
/// describes a structure, and a structure being planned may not exist yet.
/// </para>
/// <para>
/// The bonuses are percentages as stored (-2.0 means -2%), not multiplier factors. Keeping
/// the stored unit means the numbers shown in the dialog are the numbers in the game's
/// description text, so a user comparing the two sees no discrepancy.
/// </para>
/// </remarks>
public interface IRigBonusQuery
{
    /// <summary>Every known structure rig.</summary>
    /// <returns>Rigs ordered by type id; empty when the reference database is missing.</returns>
    IReadOnlyList<RigBonus> ListAll();
}