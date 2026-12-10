using Eve.Domain.Planning;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>Recipe lookup for BOM expansion (SQLite).</summary>
/// <remarks>
/// Supplies only the recipe shape; names and prices are resolved by the caller through the
/// callbacks <see cref="BomTree.Expand"/> takes. Keeping pricing out of here means the BOM
/// arithmetic has exactly one implementation and this class has exactly one job.
/// </remarks>
public sealed class SqliteRecipeSource : IRecipeSource
{
    private readonly EveDatabase _database;
    private readonly Dictionary<int, BomRecipe?> _cache = [];

    /// <summary>Create the source.</summary>
    /// <param name="database">Database gateway.</param>
    public SqliteRecipeSource(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public BomRecipe? FindManufacturingRecipe(int productTypeId)
    {
        if (_cache.TryGetValue(productTypeId, out var cached))
        {
            return cached;
        }

        var recipe = Load(productTypeId);
        _cache[productTypeId] = recipe;
        return recipe;
    }

    private BomRecipe? Load(int productTypeId)
    {
        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.Blueprint);

            long blueprintTypeId;
            int outputQuantity;
            using (var head = scope.CreateCommand(
                "SELECT blueprint_type_id, quantity FROM bp.blueprint_products " +
                "WHERE product_type_id = $product AND activity = 'manufacturing' LIMIT 1"))
            {
                head.Parameters.AddWithValue("$product", productTypeId);
                using var reader = head.ExecuteReader();
                if (!reader.Read())
                {
                    // No blueprint: a raw material. Returning null is what makes the expander
                    // treat it as a leaf instead of inventing a self-referencing recipe.
                    return null;
                }

                blueprintTypeId = reader.GetInt64(0);
                outputQuantity = reader.IsDBNull(1) ? 1 : reader.GetInt32(1);
            }

            using var command = scope.CreateCommand(
                "SELECT material_type_id, quantity FROM bp.blueprint_materials " +
                "WHERE blueprint_type_id = $blueprint AND activity = 'manufacturing' " +
                "ORDER BY material_type_id");
            command.Parameters.AddWithValue("$blueprint", blueprintTypeId);

            var materials = new List<(int TypeId, int QuantityPerRun)>();
            using (var reader = command.ExecuteReader())
            {
                while (reader.Read())
                {
                    materials.Add((reader.GetInt32(0), reader.IsDBNull(1) ? 0 : reader.GetInt32(1)));
                }
            }

            return new BomRecipe((int)blueprintTypeId, outputQuantity, materials);
        }
        catch (SqliteException)
        {
            return null;
        }
    }
}