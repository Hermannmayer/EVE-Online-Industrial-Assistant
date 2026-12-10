using Eve.Application.Rigs;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Rigs;

/// <summary>Structure rigs from the reference database.</summary>
/// <remarks>
/// <para>
/// Reads <c>ref.structure_rigs</c>, which on this machine has 111 rows and the columns
/// <c>type_id</c>, <c>mat_bonus</c>, <c>time_bonus</c>, <c>fetch_time</c>. There is no name
/// column, so the name comes from the item table -- and when that lookup misses, the type id
/// is shown rather than an empty cell, because a blank row in a picker is unpickable.
/// </para>
/// <para>
/// A missing or unreadable reference database yields an empty list instead of an exception:
/// hangar configuration must stay editable even when the rig catalogue cannot be read.
/// </para>
/// </remarks>
public sealed class SqliteRigBonusQuery : IRigBonusQuery
{
    private readonly EveDatabase _database;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database hub.</param>
    public SqliteRigBonusQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyList<RigBonus> ListAll()
    {
        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);
            using var command = scope.CreateCommand("""
                SELECT r.type_id,
                       COALESCE(i.zh_name, i.en_name, CAST(r.type_id AS TEXT)),
                       COALESCE(r.mat_bonus, 0),
                       COALESCE(r.time_bonus, 0)
                FROM structure_rigs r
                LEFT JOIN item i ON i.type_id = r.type_id
                ORDER BY r.type_id
                """);

            var rows = new List<RigBonus>();
            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                rows.Add(new RigBonus(
                    reader.GetInt32(0),
                    reader.GetString(1),
                    reader.GetDouble(2),
                    reader.GetDouble(3)));
            }

            return rows;
        }
        catch (SqliteException)
        {
            return [];
        }
    }
}