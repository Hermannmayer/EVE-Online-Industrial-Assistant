using Eve.Application.Refining;
using Eve.Application.Settings;
using Eve.Domain.Formulas;
using Eve.Domain.Skills;
using Eve.Infrastructure.Skills;

namespace Eve.Infrastructure.Refining;

/// <summary>Refining rate from character skills and hangar structure (SQLite/config).</summary>
/// <remarks>
/// <para>
/// Only refinery structures change the rate. <c>ReprocessingStructureBase</c> lists them:
/// Athanor (51%) and Tatara (52%), plus the generic citadel/engineering-complex 50%.
/// Anything else — a Raitaru, an NPC station — uses the NPC station base, because a
/// manufacturing structure has no reprocessing service at all.
/// </para>
/// <para>
/// That fallback is reported in <see cref="RefineYield.Source"/> rather than hidden: a user
/// who picks their Raitaru must not be told it gives them a structure bonus.
/// </para>
/// </remarks>
public sealed class SqliteRefineYieldQuery : IRefineYieldQuery
{
    /// <summary>Facility types that actually reprocess, keyed to the structure base table.</summary>
    private static readonly Dictionary<string, string> RefineryStructures = new(StringComparer.OrdinalIgnoreCase)
    {
        ["athanor"] = "athanor",
        ["tatara"] = "tatara",
        ["citadel"] = "citadel",
        ["engineering_complex"] = "engineering_complex",
    };

    private readonly CharConfigReader? _characters;
    private readonly IHangarConfigService? _hangars;

    /// <summary>Create the query.</summary>
    /// <param name="characters">Character config reader; null means no skills.</param>
    /// <param name="hangars">Hangar configuration; null means NPC stations only.</param>
    public SqliteRefineYieldQuery(CharConfigReader? characters = null, IHangarConfigService? hangars = null)
    {
        _characters = characters;
        _hangars = hangars;
    }

    /// <inheritdoc />
    public IReadOnlyList<string> Characters() => _characters?.ListCharacters() ?? [];

    /// <inheritdoc />
    public IReadOnlyList<(long HangarId, string Name)> Hangars()
    {
        if (_hangars is null)
        {
            return [];
        }

        try
        {
            return [.. _hangars.ListAll().Select(hangar => (hangar.HangarId, hangar.Name))];
        }
        catch (InvalidOperationException)
        {
            return [];
        }
    }

    /// <inheritdoc />
    public RefineYield Compute(string? characterName, long? hangarId)
    {
        var skills = _characters?.Load(characterName).Skills;

        string? facilityType = null;
        var rigBonus = 0.0;
        if (hangarId is { } id && _hangars is not null)
        {
            try
            {
                var config = _hangars.GetByHangarId(id);
                if (config is not null)
                {
                    facilityType = config.FacilityType;

                    // 改装件精炼加成**尚未接线**，这里恒为 0。
                    // 本机 ref.structure_rigs 只有 mat_bonus / time_bonus 两列，没有精炼加成列。
                    // 硬按材料加成去凑会让产率偏高，而产率偏高会让用户以为精炼有利可图。
                    // 宁可少算。（参数保留是为了接上时不改签名。）
                }
            }
            catch (InvalidOperationException)
            {
                facilityType = null;
            }
        }

        var isRefinery = facilityType is not null
            && RefineryStructures.TryGetValue(facilityType, out var structureKey);

        var yield = MarketFormulas.CalcRefiningYield(
            skills,
            isPlayerFacility: isRefinery,
            structureType: isRefinery ? RefineryStructures[facilityType!] : null,
            rigMult: rigBonus);

        // npc 是「没有玩家建筑」的写法，不是「一个不支持精炼的建筑」——
        // 对它说「该建筑不支持精炼」会让用户以为自己的空间站有问题。
        var isNpcStation = facilityType is null
            || string.Equals(facilityType, "npc", StringComparison.OrdinalIgnoreCase);

        var source = isNpcStation
            ? "NPC 空间站基础产率"
            : isRefinery
                ? $"玩家精炼建筑（{facilityType}）"
                : $"该建筑（{facilityType}）不支持精炼，按 NPC 站基础产率";

        return new RefineYield(yield, source, isRefinery);
    }
}