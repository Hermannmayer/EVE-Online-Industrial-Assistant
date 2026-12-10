using Eve.Application.Queries;
using Eve.Domain.Formulas;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>Refining breakdown (SQLite).</summary>
public sealed class SqliteRefineQuery : IRefineQuery
{
    /// <summary>Category id for asteroids and ice -- the only genuinely reprocessable items.</summary>
    /// <remarks>v1's own research script guards on the same value.</remarks>
    private const int AsteroidCategoryId = 25;

    private readonly EveDatabase _database;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database gateway.</param>
    public SqliteRefineQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public RefineSource Load(int typeId, int regionId)
    {
        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref, DatabaseAlias.Market);

            string name;
            double unitPrice;
            int categoryId;
            using (var head = scope.CreateCommand(
                "SELECT COALESCE(i.zh_name, i.en_name, ''), COALESCE(p.sell_price, 0), COALESCE(i.category_id, 0) " +
                "FROM ref.item i " +
                "LEFT JOIN mkt.market_prices p ON p.type_id = i.type_id AND p.region_id = $region " +
                "WHERE i.type_id = $type"))
            {
                head.Parameters.AddWithValue("$type", typeId);
                head.Parameters.AddWithValue("$region", regionId);
                using var reader = head.ExecuteReader();
                if (!reader.Read())
                {
                    return new RefineSource(typeId, string.Empty, 0, []);
                }

                name = reader.IsDBNull(0) ? string.Empty : reader.GetString(0);
                unitPrice = reader.IsDBNull(1) ? 0 : reader.GetDouble(1);
                categoryId = reader.IsDBNull(2) ? 0 : reader.GetInt32(2);
            }

            // This table mirrors the manufacturing bill of materials for anything that is not
            // an asteroid, so a manufactured item would report its build cost as reprocessing
            // output (a T2 charge shows 4,000% profit). v1's research script guards on the
            // same category rather than inventing a different rule.
            if (categoryId != AsteroidCategoryId)
            {
                return new RefineSource(typeId, name, unitPrice, []);
            }

            using var command = scope.CreateCommand(
                "SELECT rm.material_type_id, COALESCE(mi.zh_name, mi.en_name, ''), rm.quantity, " +
                "       COALESCE(p.sell_price, 0) " +
                "FROM ref.reprocessing_materials rm " +
                "LEFT JOIN ref.item mi ON mi.type_id = rm.material_type_id " +
                "LEFT JOIN mkt.market_prices p ON p.type_id = rm.material_type_id AND p.region_id = $region " +
                "WHERE rm.type_id = $type " +
                "ORDER BY rm.material_type_id");
            command.Parameters.AddWithValue("$type", typeId);
            command.Parameters.AddWithValue("$region", regionId);

            var materials = new List<RefineMaterialLine>();
            using (var reader = command.ExecuteReader())
            {
                while (reader.Read())
                {
                    materials.Add(new RefineMaterialLine(
                        TypeId: reader.GetInt32(0),
                        Name: reader.IsDBNull(1) ? string.Empty : reader.GetString(1),
                        BaseQuantity: reader.IsDBNull(2) ? 0 : reader.GetDouble(2),
                        UnitPrice: reader.IsDBNull(3) ? 0 : reader.GetDouble(3)));
                }
            }

            return new RefineSource(typeId, name, unitPrice, materials);
        }
        catch (SqliteException)
        {
            return new RefineSource(typeId, string.Empty, 0, []);
        }
    }
}