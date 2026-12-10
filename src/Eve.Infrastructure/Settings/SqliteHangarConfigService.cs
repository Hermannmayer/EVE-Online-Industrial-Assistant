using System.Globalization;
using System.Text.Json;
using Eve.Application.Settings;
using Eve.Domain.Formulas;
using Eve.Domain.Industry;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Settings;

/// <summary>Hangar industry configuration, stored in <c>user.hangars</c>.</summary>
/// <remarks>
/// <para>
/// Column names follow v1's schema exactly (<c>facility_type</c>, <c>facility_tax</c>,
/// <c>rigs</c>) so both applications keep sharing one database file.
/// </para>
/// <para>
/// <c>facility_tax</c> holds a **percentage**, not a fraction: the real database has 1.0
/// for a Raitaru configured at 1%. Conversion happens in
/// <see cref="FacilityBonuses.TaxFraction"/>.
/// </para>
/// </remarks>
public sealed class SqliteHangarConfigService : IHangarConfigService
{
    private readonly EveDatabase _database;

    /// <summary>Create the service.</summary>
    /// <param name="database">Database gateway.</param>
    public SqliteHangarConfigService(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public Task<IReadOnlyList<HangarIndustryConfig>> ListAllAsync(CancellationToken cancellationToken = default)
    {
        return Task.Run<IReadOnlyList<HangarIndustryConfig>>(() =>
        {
            try
            {
                using var scope = _database.AcquireReadOnly(DatabaseAlias.User);
                using var command = scope.CreateCommand(
                    "SELECT id, name, solar_system_id, facility_type, facility_tax, rigs " +
                    "FROM user.hangars ORDER BY id");

                var result = new List<HangarIndustryConfig>();
                using var reader = command.ExecuteReader();
                while (reader.Read())
                {
                    result.Add(Read(reader));
                }

                return result;
            }
            catch (SqliteException)
            {
                return [];
            }
        }, cancellationToken);
    }

    /// <inheritdoc />
    public Task<HangarIndustryConfig?> GetAsync(long hangarId, CancellationToken cancellationToken = default)
    {
        return Task.Run<HangarIndustryConfig?>(() =>
        {
            try
            {
                using var scope = _database.AcquireReadOnly(DatabaseAlias.User);
                using var command = scope.CreateCommand(
                    "SELECT id, name, solar_system_id, facility_type, facility_tax, rigs " +
                    "FROM user.hangars WHERE id = $id");
                command.Parameters.AddWithValue("$id", hangarId);

                using var reader = command.ExecuteReader();
                return reader.Read() ? Read(reader) : null;
            }
            catch (SqliteException)
            {
                return null;
            }
        }, cancellationToken);
    }

    /// <inheritdoc />
    public async Task<HangarMultipliers> GetMultipliersAsync(
        long? hangarId,
        CancellationToken cancellationToken = default)
    {
        if (hangarId is not { } id)
        {
            return HangarMultipliers.Unconfigured;
        }

        var config = await GetAsync(id, cancellationToken).ConfigureAwait(false);
        if (config is null)
        {
            return HangarMultipliers.Unconfigured;
        }

        var structure = FacilityBonuses.For(config.FacilityType);
        var bonuses = ReadRigBonuses(config.RigTypeIds);
        var (rigMaterial, rigTime, rigCost) = FacilityBonuses.CombineRigs(
            bonuses.Select(b => b.Material),
            bonuses.Select(b => b.Time),
            bonuses.Select(b => b.Cost));

        var tax = FacilityBonuses.TaxFraction(
            config.FacilityTaxPercent,
            FormulaConstants.FacilityTaxNpc);

        var source = $"{config.Name} · {FacilityLabel(config.FacilityType)} · "
            + $"税 {(tax * 100).ToString("0.##", CultureInfo.InvariantCulture)}%"
            + (bonuses.Count == 0 ? string.Empty : $" · {bonuses.Count} 个改装件");

        return new HangarMultipliers(
            structure.Material * rigMaterial,
            structure.Time * rigTime,
            structure.Cost * rigCost,
            tax,
            source);
    }

    /// <inheritdoc />
    public Task<HangarIndustryConfig> SaveAsync(
        HangarIndustryConfig config,
        CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(config);

        return Task.Run(() =>
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var transaction = scope.Connection.BeginTransaction();

            using (var command = scope.CreateCommand(
                "UPDATE user.hangars SET facility_type = $type, facility_tax = $tax, rigs = $rigs " +
                "WHERE id = $id"))
            {
                command.Transaction = transaction;
                command.Parameters.AddWithValue("$type", config.FacilityType);
                command.Parameters.AddWithValue(
                    "$tax",
                    config.FacilityTaxPercent is { } percent ? percent : DBNull.Value);
                command.Parameters.AddWithValue(
                    "$rigs",
                    JsonSerializer.Serialize(config.RigTypeIds));
                command.Parameters.AddWithValue("$id", config.HangarId);

                if (command.ExecuteNonQuery() == 0)
                {
                    throw new InvalidOperationException($"机库 {config.HangarId} 不存在");
                }
            }

            transaction.Commit();
            return config;
        }, cancellationToken);
    }

    /// <summary>Read rig bonuses from <c>ref.structure_rigs</c>.</summary>
    /// <param name="rigTypeIds">Configured rig type ids.</param>
    /// <returns>Bonuses in the same order as <paramref name="rigTypeIds"/>, missing rigs skipped.</returns>
    /// <remarks>
    /// <c>cost_bonus</c> is read only when the column exists: this machine's table predates
    /// it. v1 treats the missing column as zero so the cost multiplier stays unchanged
    /// rather than gaining a discount that is not in the data.
    /// </remarks>
    private List<(double Material, double Time, double Cost)> ReadRigBonuses(
        IReadOnlyList<int> rigTypeIds)
    {
        var result = new List<(double, double, double)>();
        if (rigTypeIds.Count == 0)
        {
            return result;
        }

        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);

            var hasCost = false;
            using (var pragma = scope.CreateCommand("PRAGMA ref.table_info(structure_rigs)"))
            using (var reader = pragma.ExecuteReader())
            {
                while (reader.Read())
                {
                    if (string.Equals(reader.GetString(1), "cost_bonus", StringComparison.Ordinal))
                    {
                        hasCost = true;
                    }
                }
            }

            var placeholders = string.Join(", ", rigTypeIds.Select((_, i) => $"$r{i}"));
            using var command = scope.CreateCommand(
                $"SELECT mat_bonus, time_bonus{(hasCost ? ", cost_bonus" : string.Empty)} " +
                $"FROM ref.structure_rigs WHERE type_id IN ({placeholders})");
            for (var i = 0; i < rigTypeIds.Count; i++)
            {
                command.Parameters.AddWithValue($"$r{i}", rigTypeIds[i]);
            }

            using var rows = command.ExecuteReader();
            while (rows.Read())
            {
                result.Add((
                    rows.IsDBNull(0) ? 0 : rows.GetDouble(0),
                    rows.IsDBNull(1) ? 0 : rows.GetDouble(1),
                    hasCost && !rows.IsDBNull(2) ? rows.GetDouble(2) : 0));
            }
        }
        catch (SqliteException)
        {
            // The rig table is optional data; without it the structure base still applies.
            return [];
        }

        return result;
    }

    private static string FacilityLabel(string facilityType) =>
        facilityType.Trim().ToLowerInvariant() switch
        {
            "raitaru" => "莱塔卢",
            "azbel" => "阿兹贝尔",
            "sotiyo" => "索迪约",
            _ => "NPC 空间站",
        };

    private static HangarIndustryConfig Read(SqliteDataReader reader)
    {
        var rigs = new List<int>();
        var raw = reader.IsDBNull(5) ? null : reader.GetString(5);
        if (!string.IsNullOrWhiteSpace(raw))
        {
            try
            {
                rigs.AddRange(JsonSerializer.Deserialize<List<int>>(raw) ?? []);
            }
            catch (JsonException)
            {
                // A malformed rig list should not make the hangar unusable.
            }
        }

        return new HangarIndustryConfig(
            HangarId: reader.GetInt64(0),
            Name: reader.IsDBNull(1) ? string.Empty : reader.GetString(1),
            SolarSystemId: reader.IsDBNull(2) ? null : reader.GetInt32(2),
            FacilityType: reader.IsDBNull(3) ? "npc" : reader.GetString(3),
            FacilityTaxPercent: reader.IsDBNull(4) ? null : reader.GetDouble(4),
            RigTypeIds: rigs);
    }
}