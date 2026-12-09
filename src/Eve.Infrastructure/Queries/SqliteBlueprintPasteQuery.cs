using System.Globalization;
using Eve.Application.Queries;
using Eve.Domain.Blueprints;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>Blueprint paste resolution (SQLite).</summary>
/// <remarks>Reads ref and bp; writes nothing.</remarks>
public sealed class SqliteBlueprintPasteQuery : IBlueprintPasteQuery
{
    private readonly EveDatabase _database;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database.</param>
    public SqliteBlueprintPasteQuery(EveDatabase database) => _database = database;

    /// <inheritdoc />
    public BlueprintPasteResolution Resolve(string? raw)
    {
        var parsed = BlueprintPasteParser.Parse(raw);
        if (parsed.Rows.Count == 0)
        {
            return new BlueprintPasteResolution([], 0, 0, parsed.Malformed);
        }

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref, DatabaseAlias.Blueprint);

        var materialRows = 0;
        var unresolvedRows = 0;
        var grouped = new Dictionary<(int Id, bool Bpo, int Me, int Te, int Runs), int>();
        var names = new Dictionary<int, string>();

        foreach (var row in parsed.Rows)
        {
            var blueprintId = LookupBlueprint(scope, row.Name);
            if (blueprintId is null)
            {
                // Distinguish the two rejection reasons: a material copied along with the
                // hangar is expected noise, an unrecognised blueprint name is not.
                if (IsMaterial(scope, row.Name))
                {
                    materialRows++;
                }
                else
                {
                    unresolvedRows++;
                }

                continue;
            }

            var key = (blueprintId.Value, row.IsBpo, row.MaterialEfficiency, row.TimeEfficiency, row.Runs);
            grouped[key] = grouped.TryGetValue(key, out var count) ? count + 1 : 1;
            names.TryAdd(blueprintId.Value, row.Name);
        }

        var resolved = grouped
            .Select(pair => new ResolvedBlueprint(
                pair.Key.Id,
                names.TryGetValue(pair.Key.Id, out var name) ? name : pair.Key.Id.ToString(CultureInfo.InvariantCulture),
                pair.Key.Me,
                pair.Key.Te,
                pair.Key.Runs,
                pair.Key.Bpo,
                pair.Value))
            .ToList();

        return new BlueprintPasteResolution(resolved, materialRows, unresolvedRows, parsed.Malformed);
    }

    /// <summary>Resolve a pasted name to a blueprint type id.</summary>
    /// <param name="scope">Connection scope.</param>
    /// <param name="name">Pasted name.</param>
    /// <returns>Blueprint type id, or null.</returns>
    /// <remarks>
    /// Two passes, both needed:
    /// <para>
    /// ① exact name match, accepted only when that type really has a blueprint. Reaction
    /// formulas count: they are legitimately in the blueprint hangar, and accepting only
    /// manufacturing would silently drop them, after which a full sync decides the stored
    /// copies are missing and deletes them.
    /// </para>
    /// <para>
    /// ② for T2 names the blueprint name differs from the product name ("X蓝图 II" vs
    /// "X II"), so the suffix is swapped and the product is looked up. This pass is only
    /// reached when pass ① did **not** match a non-blueprint item, which is what stops a
    /// material line like "碳纤维" from being imported as a blueprint.
    /// </para>
    /// </remarks>
    private static int? LookupBlueprint(EveConnectionScope scope, string name)
    {
        using var exact = scope.CreateCommand(
            "SELECT type_id FROM ref.item WHERE zh_name = $name OR en_name = $name LIMIT 1");
        exact.Parameters.AddWithValue("$name", name);

        if (exact.ExecuteScalar() is long typeId)
        {
            return HasBlueprint(scope, (int)typeId) ? (int)typeId : null;
        }

        foreach (var suffix in new[] { "蓝图 II", "蓝图 I", "蓝图 III" })
        {
            if (!name.Contains(suffix, StringComparison.Ordinal))
            {
                continue;
            }

            var productName = name.Replace(suffix, suffix.Replace("蓝图", string.Empty, StringComparison.Ordinal), StringComparison.Ordinal);
            using var product = scope.CreateCommand(
                "SELECT type_id FROM ref.item WHERE zh_name = $name LIMIT 1");
            product.Parameters.AddWithValue("$name", productName);
            if (product.ExecuteScalar() is not long productId)
            {
                break;
            }

            using var blueprint = scope.CreateCommand("""
                SELECT blueprint_type_id FROM bp.blueprint_products
                WHERE product_type_id = $product AND activity IN ('manufacturing', 'reaction')
                LIMIT 1
                """);
            blueprint.Parameters.AddWithValue("$product", productId);
            if (blueprint.ExecuteScalar() is long resolved)
            {
                return (int)resolved;
            }

            // Only the first matching suffix is worth trying: they are mutually exclusive.
            break;
        }

        return null;
    }

    private static bool HasBlueprint(EveConnectionScope scope, int typeId)
    {
        using var command = scope.CreateCommand("""
            SELECT 1 FROM bp.blueprint_products
            WHERE blueprint_type_id = $id AND activity IN ('manufacturing', 'reaction')
            LIMIT 1
            """);
        command.Parameters.AddWithValue("$id", typeId);
        return command.ExecuteScalar() is not null;
    }

    private static bool IsMaterial(EveConnectionScope scope, string name)
    {
        using var command = scope.CreateCommand(
            "SELECT type_id FROM ref.item WHERE zh_name = $name OR en_name = $name LIMIT 1");
        command.Parameters.AddWithValue("$name", name);
        return command.ExecuteScalar() is not null;
    }
/// <inheritdoc />
    public BlueprintReviewPlan BuildReview(string? raw, int hangarId)
    {
        var resolution = Resolve(raw);
        if (resolution.Rows.Count == 0)
        {
            return new BlueprintReviewPlan([], [], resolution.MaterialRows, resolution.UnresolvedRows);
        }

        using var scope = _database.AcquireReadOnly(DatabaseAlias.User);

        // Occupancy is read here so the review can warn before anything is written: a row a
        // plan uses cannot be deleted, and telling the user afterwards is too late.
        var occupied = LoadOccupiedRowIds(scope);

        var groups = resolution.Rows
            .Select(row => new ReviewGroup(
                row.BlueprintTypeId,
                row.Name,
                row.IsBpo,
                row.MaterialEfficiency,
                row.TimeEfficiency,
                // The paste collapses identical entries into one row with a quantity; the
                // sync planner wants one entry per copy, so repeat it.
                Repeat(row.Runs, row.Quantity),
                LoadExisting(scope, hangarId, row)))
            .ToList();

        return new BlueprintReviewPlan(groups, occupied, resolution.MaterialRows, resolution.UnresolvedRows);
    }

    private static List<int> Repeat(int value, int count)
    {
        var result = new List<int>(Math.Max(count, 0));
        for (var i = 0; i < count; i++)
        {
            result.Add(value);
        }

        return result;
    }

    private static List<Eve.Domain.Blueprints.BlueprintRowSnapshot> LoadExisting(
        EveConnectionScope scope,
        int hangarId,
        ResolvedBlueprint row)
    {
        using var command = scope.CreateCommand("""
            SELECT id, runs, quantity, notes FROM user.user_blueprints
            WHERE hangar_id = $hangar AND blueprint_type_id = $bp
              AND is_bpo = $bpo AND me_level = $me AND te_level = $te
            ORDER BY id
            """);
        command.Parameters.AddWithValue("$hangar", hangarId);
        command.Parameters.AddWithValue("$bp", row.BlueprintTypeId);
        command.Parameters.AddWithValue("$bpo", row.IsBpo ? 1 : 0);
        command.Parameters.AddWithValue("$me", row.MaterialEfficiency);
        command.Parameters.AddWithValue("$te", row.TimeEfficiency);

        var rows = new List<Eve.Domain.Blueprints.BlueprintRowSnapshot>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            rows.Add(new Eve.Domain.Blueprints.BlueprintRowSnapshot(
                reader.GetInt64(0),
                reader.IsDBNull(1) ? 0 : reader.GetInt32(1),
                reader.IsDBNull(2) ? 1 : reader.GetInt32(2),
                reader.IsDBNull(3) ? null : reader.GetString(3)));
        }

        return rows;
    }

    private static HashSet<long> LoadOccupiedRowIds(EveConnectionScope scope)
    {
        var result = new HashSet<long>();
        using var command = scope.CreateCommand("""
            SELECT DISTINCT b.blueprint_id
            FROM user.plan_blueprint_bindings b
            JOIN user.production_plans p ON p.id = b.plan_id
            WHERE lower(coalesce(p.status, '')) NOT IN ('completed', 'done', 'cancelled')
            """);

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            if (!reader.IsDBNull(0))
            {
                result.Add(reader.GetInt64(0));
            }
        }

        return result;
    }
}