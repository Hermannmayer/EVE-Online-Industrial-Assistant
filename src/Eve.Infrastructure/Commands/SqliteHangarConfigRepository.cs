using System.Text.Json;
using Eve.Application.Commands;
using Eve.Domain.Industry;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Commands;

/// <summary>SQLite repository for <c>user.hangars</c> facility, tax and rig configurations.</summary>
/// <param name="database">Connection factory.</param>
public sealed class SqliteHangarConfigRepository(EveDatabase database) : IHangarConfigRepository
{
    private const string SelectColumns =
        "SELECT id, COALESCE(name, ''), COALESCE(notes, ''), solar_system_id, COALESCE(facility_type, 'npc'), COALESCE(facility_tax, 0.0025), rigs FROM user.hangars";

    /// <inheritdoc />
    public Task<IReadOnlyList<HangarFacilityConfig>> ListAllAsync(CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();

        using var scope = database.AcquireReadOnly(DatabaseAlias.User);
        using var command = scope.CreateCommand($"{SelectColumns} ORDER BY id");
        using var reader = command.ExecuteReader();

        var results = new List<HangarFacilityConfig>();
        while (reader.Read())
        {
            results.Add(ReadRow(reader));
        }

        return Task.FromResult<IReadOnlyList<HangarFacilityConfig>>(results);
    }

    /// <inheritdoc />
    public Task<HangarFacilityConfig?> GetByIdAsync(long id, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();

        using var scope = database.AcquireReadOnly(DatabaseAlias.User);
        using var command = scope.CreateCommand($"{SelectColumns} WHERE id = @id");
        command.Parameters.AddWithValue("@id", id);
        using var reader = command.ExecuteReader();

        return Task.FromResult(reader.Read() ? ReadRow(reader) : null);
    }

    /// <inheritdoc />
    public Task<long> CreateAsync(
        string name,
        string notes,
        int? solarSystemId,
        string facilityType,
        double facilityTax,
        IReadOnlyList<string> rigs,
        CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        ArgumentException.ThrowIfNullOrWhiteSpace(name);
        ArgumentNullException.ThrowIfNull(rigs);

        using var scope = database.Acquire(DatabaseAlias.User);
        using var command = scope.CreateCommand(
            """
            INSERT INTO user.hangars (name, notes, solar_system_id, facility_type, facility_tax, rigs)
            VALUES (@name, @notes, @solarSystemId, @facilityType, @facilityTax, @rigs);
            SELECT last_insert_rowid();
            """);
        command.Parameters.AddWithValue("@name", name);
        command.Parameters.AddWithValue("@notes", notes ?? string.Empty);
        command.Parameters.AddWithValue("@solarSystemId", (object?)solarSystemId ?? DBNull.Value);
        command.Parameters.AddWithValue("@facilityType", string.IsNullOrWhiteSpace(facilityType) ? "npc" : facilityType);
        command.Parameters.AddWithValue("@facilityTax", facilityTax);
        command.Parameters.AddWithValue("@rigs", SerializeRigs(rigs));

        var id = (long)(command.ExecuteScalar() ?? 0L);
        scope.Commit();
        return Task.FromResult(id);
    }

    /// <inheritdoc />
    public Task UpdateAsync(HangarFacilityConfig config, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        ArgumentNullException.ThrowIfNull(config);

        using var scope = database.Acquire(DatabaseAlias.User);
        using var command = scope.CreateCommand(
            """
            UPDATE user.hangars
            SET name = @name,
                notes = @notes,
                solar_system_id = @solarSystemId,
                facility_type = @facilityType,
                facility_tax = @facilityTax,
                rigs = @rigs
            WHERE id = @id
            """);
        command.Parameters.AddWithValue("@id", config.Id);
        command.Parameters.AddWithValue("@name", config.Name);
        command.Parameters.AddWithValue("@notes", config.Notes ?? string.Empty);
        command.Parameters.AddWithValue("@solarSystemId", (object?)config.SolarSystemId ?? DBNull.Value);
        command.Parameters.AddWithValue("@facilityType", string.IsNullOrWhiteSpace(config.FacilityType) ? "npc" : config.FacilityType);
        command.Parameters.AddWithValue("@facilityTax", config.FacilityTax);
        command.Parameters.AddWithValue("@rigs", SerializeRigs(config.Rigs));
        command.ExecuteNonQuery();
        scope.Commit();

        return Task.CompletedTask;
    }

    /// <inheritdoc />
    public Task DeleteAsync(long id, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();

        using var scope = database.Acquire(DatabaseAlias.User);
        using var command = scope.CreateCommand("DELETE FROM user.hangars WHERE id = @id");
        command.Parameters.AddWithValue("@id", id);
        command.ExecuteNonQuery();
        scope.Commit();

        return Task.CompletedTask;
    }

    private static HangarFacilityConfig ReadRow(SqliteDataReader reader)
    {
        var rigsJson = reader.IsDBNull(6) ? null : reader.GetString(6);
        return new HangarFacilityConfig(
            Id: reader.GetInt64(0),
            Name: reader.GetString(1),
            Notes: reader.GetString(2),
            SolarSystemId: reader.IsDBNull(3) ? null : reader.GetInt32(3),
            FacilityType: reader.GetString(4),
            FacilityTax: reader.GetDouble(5),
            Rigs: DeserializeRigs(rigsJson));
    }

    private static string SerializeRigs(IReadOnlyList<string> rigs) =>
        JsonSerializer.Serialize(rigs ?? []);

    private static IReadOnlyList<string> DeserializeRigs(string? json)
    {
        if (string.IsNullOrWhiteSpace(json))
        {
            return [];
        }

        try
        {
            return JsonSerializer.Deserialize<List<string>>(json) ?? [];
        }
        catch (JsonException)
        {
            return [];
        }
    }
}
