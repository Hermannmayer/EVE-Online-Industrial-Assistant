using System.Globalization;
using Eve.Application.Queries;
using Eve.Domain.Planning;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>Procurement list query (SQLite).</summary>
/// <remarks>
/// Reads user (plans, inventory), bp (recipes) and mkt (prices); writes nothing.
/// All arithmetic is delegated to <see cref="PlanAggregation"/>.
/// </remarks>
public sealed class SqliteProcurementQuery : IProcurementQuery
{
    /// <summary>Statuses whose plans still need materials.</summary>
    /// <remarks>
    /// Finished plans (completed/done) are excluded: their materials have already been
    /// consumed, so counting them would tell the user to buy things twice.
    /// </remarks>
    private static readonly string[] ActiveStatuses = ["pending", "in_progress", "running", "ready"];

    private readonly EveDatabase _database;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database.</param>
    public SqliteProcurementQuery(EveDatabase database) => _database = database;

    /// <inheritdoc />
    public ProcurementListResult Build(int regionId = 10000002)
    {
        using var scope = _database.AcquireReadOnly(
            DatabaseAlias.User, DatabaseAlias.Blueprint, DatabaseAlias.Market, DatabaseAlias.Ref);

        var plans = LoadPlans(scope);
        if (plans.Count == 0)
        {
            return new ProcurementListResult([], 0, 0, 0);
        }

        var selfMade = PlanAggregation.SelfMadeTypeIds(plans.Select(p => p.Row));
        var groupNeed = new Dictionary<int, Dictionary<int, double>>();
        var contributing = 0;

        foreach (var plan in plans)
        {
            // Zero-run lines contribute nothing: they are not running, so their materials
            // are not something the user needs to buy.
            if (PlanAggregation.TotalRuns(plan.Row) <= 0)
            {
                continue;
            }

            var needs = PlanAggregation.IsScience(plan.Row.Activity)
                ? PlanAggregation.SciencePlanNeeds(plan.Row, plan.ScienceNeeds)
                : PlanAggregation.ManufacturingPlanNeeds(plan.Row, plan.Recipe, selfMade);

            var added = false;
            foreach (var need in needs)
            {
                Accumulate(groupNeed, plan.Row.MatHangarId, need.TypeId, need.Quantity);
                added = true;
            }

            if (added)
            {
                contributing++;
            }
        }

        // Forced-start shortages also count as demand: the user already committed to those
        // runs, so the gap has to be bought even though the recipe path did not produce it.
        foreach (var plan in plans)
        {
            foreach (var need in PlanAggregation.ShortagePlanNeeds(plan.Row, plan.Shortages))
            {
                Accumulate(groupNeed, plan.Row.MatHangarId, need.TypeId, need.Quantity);
            }
        }

        var inventory = LoadInventoryByHangar(scope, groupNeed.Keys);
        var typeIds = groupNeed.Values.SelectMany(b => b.Keys).Distinct().ToList();
        var prices = LoadPrices(scope, typeIds, regionId);
        var volumes = LoadVolumes(scope, typeIds);

        // Merge need/owned/to_buy here rather than calling AggregateProcurement:
        // that API keys by int?, and a Dictionary<int?, ...> local violates TKey : notnull.
        // The merge itself is three lines and the arithmetic stays in the domain.
        var needMap = new Dictionary<int, double>();
        var ownedMap = new Dictionary<int, double>();
        var toBuyMap = new Dictionary<int, double>();
        foreach (var (hangarKey, bucket) in groupNeed)
        {
            inventory.TryGetValue(hangarKey, out var stock);
            foreach (var (typeId, needAmount) in bucket)
            {
                var owned = stock is not null && stock.TryGetValue(typeId, out var have) ? have : 0;
                var toBuy = Math.Max(0, needAmount - owned);

                needMap[typeId] = needMap.TryGetValue(typeId, out var n) ? n + needAmount : needAmount;
                ownedMap[typeId] = ownedMap.TryGetValue(typeId, out var o) ? o + owned : owned;
                toBuyMap[typeId] = toBuyMap.TryGetValue(typeId, out var t) ? t + toBuy : toBuy;
            }
        }

        var result = PlanAggregation.BuildProcurementRows(
            new PlanNeedMerge(needMap, ownedMap, toBuyMap), prices, volumes);

        var names = LoadNames(scope, result.Rows.Select(r => r.TypeId).ToList());
        var rows = result.Rows
            .Select(r => new ProcurementListRow(
                r.TypeId,
                names.TryGetValue(r.TypeId, out var name) ? name : r.TypeId.ToString(CultureInfo.InvariantCulture),
                r.Need,
                r.Owned,
                r.ToBuy,
                r.Price,
                r.Total,
                r.Volume,
                r.Spread))
            .ToList();

        return new ProcurementListResult(rows, result.TotalCost, result.TotalVolume, contributing);
    }

    private static List<PlanInput> LoadPlans(EveConnectionScope scope)
    {
        var statuses = string.Join(",", ActiveStatuses.Select((_, i) => "$s" + i));
        using var command = scope.CreateCommand($"""
            SELECT id, product_type_id, sub_level, status, runs, parallels, me_level,
                   activity, mat_hangar_id, material_short
            FROM user.production_plans
            WHERE lower(coalesce(status, '')) IN ({statuses})
            ORDER BY id
            """);

        for (var i = 0; i < ActiveStatuses.Length; i++)
        {
            command.Parameters.AddWithValue("$s" + i, ActiveStatuses[i]);
        }

        using var reader = command.ExecuteReader();
        var rows = new List<(PlanAggregateRow Row, string? Shortage)>();
        while (reader.Read())
        {
            var row = new PlanAggregateRow(
                ProductTypeId: reader.GetInt32(1),
                ChildLevel: reader.IsDBNull(2) ? 0 : reader.GetInt32(2),
                Status: reader.IsDBNull(3) ? null : reader.GetString(3),
                Runs: reader.IsDBNull(4) ? 0 : reader.GetInt32(4),
                Parallels: reader.IsDBNull(5) ? 1 : reader.GetInt32(5),
                MeLevel: reader.IsDBNull(6) ? 0 : reader.GetInt32(6))
            {
                Activity = reader.IsDBNull(7) ? null : reader.GetString(7),
                MatHangarId = reader.IsDBNull(8) || reader.GetInt64(8) == 0 ? null : (int)reader.GetInt64(8),
            };

            rows.Add((row, reader.IsDBNull(9) ? null : reader.GetString(9)));
        }

        reader.Close();

        var result = new List<PlanInput>(rows.Count);
        foreach (var (row, shortageJson) in rows)
        {
            result.Add(new PlanInput(
                row,
                LoadRecipe(scope, row.ProductTypeId),
                ParseShortages(shortageJson),
                []));
        }

        return result;
    }

    /// <summary>Read the manufacturing recipe for a product.</summary>
    /// <param name="scope">Connection scope.</param>
    /// <param name="productTypeId">Product type id.</param>
    /// <returns>Recipe materials; empty when the product has no manufacturing blueprint.</returns>
    /// <remarks>
    /// wastefactor uses COALESCE(wastefactor, 10) -- the column default is 10, not 0.
    /// Treating a missing value as 0 would under-count waste and make cost estimates
    /// systematically low (a lesson already learned once on this project).
    /// </remarks>
    private static List<RecipeMaterial> LoadRecipe(EveConnectionScope scope, int productTypeId)
    {
        using var command = scope.CreateCommand("""
            SELECT m.material_type_id, m.quantity, COALESCE(m.wastefactor, 10)
            FROM bp.blueprint_products p
            JOIN bp.blueprint_materials m ON m.blueprint_type_id = p.blueprint_type_id
            WHERE p.product_type_id = $pid AND p.activity = 'manufacturing'
              AND m.activity = 'manufacturing'
            """);
        command.Parameters.AddWithValue("$pid", productTypeId);

        using var reader = command.ExecuteReader();
        var materials = new List<RecipeMaterial>();
        while (reader.Read())
        {
            materials.Add(new RecipeMaterial(
                reader.GetInt32(0),
                reader.IsDBNull(1) ? 0 : reader.GetInt32(1),
                reader.IsDBNull(2) ? 10 : reader.GetInt32(2)));
        }

        return materials;
    }

    /// <summary>Parse the material_short JSON into needs.</summary>
    /// <param name="json">Raw JSON; may be null or malformed.</param>
    /// <returns>Shortage needs; empty on parse failure.</returns>
    /// <remarks>
    /// A malformed blob is skipped rather than thrown: one bad row must not block the
    /// whole procurement list.
    /// </remarks>
    private static List<PlanMaterialNeed> ParseShortages(string? json)
    {
        if (string.IsNullOrWhiteSpace(json))
        {
            return [];
        }

        try
        {
            using var document = System.Text.Json.JsonDocument.Parse(json);
            var needs = new List<PlanMaterialNeed>();
            foreach (var property in document.RootElement.EnumerateObject())
            {
                if (int.TryParse(property.Name, NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId)
                    && property.Value.TryGetDouble(out var quantity)
                    && quantity > 0)
                {
                    needs.Add(new PlanMaterialNeed(typeId, quantity));
                }
            }

            return needs;
        }
        catch (System.Text.Json.JsonException)
        {
            return [];
        }
    }

    private static Dictionary<int, IReadOnlyDictionary<int, double>> LoadInventoryByHangar(
        EveConnectionScope scope,
        IEnumerable<int> hangarIds)
    {
        var result = new Dictionary<int, IReadOnlyDictionary<int, double>>();
        foreach (var hangarId in hangarIds.Distinct())
        {
            using var command = scope.CreateCommand("""
                SELECT type_id, SUM(quantity) FROM user.inventory_items
                WHERE hangar_id = $h GROUP BY type_id
                """);
            command.Parameters.AddWithValue("$h", hangarId);

            using var reader = command.ExecuteReader();
            var stock = new Dictionary<int, double>();
            while (reader.Read())
            {
                stock[reader.GetInt32(0)] = reader.IsDBNull(1) ? 0 : reader.GetDouble(1);
            }

            result[hangarId] = stock;
        }

        return result;
    }

    private static Dictionary<int, MarketQuote> LoadPrices(EveConnectionScope scope, List<int> typeIds, int regionId)
    {
        var result = new Dictionary<int, MarketQuote>();
        foreach (var chunk in Chunk(typeIds, 400))
        {
            var placeholders = string.Join(",", chunk.Select((_, i) => "$t" + i));
            using var command = scope.CreateCommand($"""
                SELECT type_id, sell_price, buy_price FROM mkt.market_prices
                WHERE region_id = $region AND type_id IN ({placeholders})
                """);
            command.Parameters.AddWithValue("$region", regionId);
            for (var i = 0; i < chunk.Count; i++)
            {
                command.Parameters.AddWithValue("$t" + i, chunk[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var typeId = reader.GetInt32(0);
                var sell = reader.IsDBNull(1) ? 0 : reader.GetDouble(1);
                var buy = reader.IsDBNull(2) ? 0 : reader.GetDouble(2);

                // Same type may appear on several fetch dates: keep the best quote.
                if (!result.TryGetValue(typeId, out var existing)
                    || sell > existing.Sell
                    || buy > existing.Buy)
                {
                    result[typeId] = new MarketQuote(Math.Max(sell, existing.Sell), Math.Max(buy, existing.Buy));
                }
            }
        }

        return result;
    }

    private static Dictionary<int, double> LoadVolumes(EveConnectionScope scope, List<int> typeIds)
    {
        var result = new Dictionary<int, double>();
        foreach (var chunk in Chunk(typeIds, 400))
        {
            var placeholders = string.Join(",", chunk.Select((_, i) => "$t" + i));
            using var command = scope.CreateCommand($"""
                SELECT type_id, COALESCE(volume, 0) FROM ref.item WHERE type_id IN ({placeholders})
                """);
            for (var i = 0; i < chunk.Count; i++)
            {
                command.Parameters.AddWithValue("$t" + i, chunk[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                result[reader.GetInt32(0)] = reader.IsDBNull(1) ? 0 : reader.GetDouble(1);
            }
        }

        return result;
    }

    private static Dictionary<int, string> LoadNames(EveConnectionScope scope, List<int> typeIds)
    {
        var result = new Dictionary<int, string>();
        foreach (var chunk in Chunk(typeIds, 400))
        {
            var placeholders = string.Join(",", chunk.Select((_, i) => "$t" + i));
            using var command = scope.CreateCommand($"""
                SELECT type_id, COALESCE(NULLIF(zh_name, ''), en_name)
                FROM ref.item WHERE type_id IN ({placeholders})
                """);
            for (var i = 0; i < chunk.Count; i++)
            {
                command.Parameters.AddWithValue("$t" + i, chunk[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                if (!reader.IsDBNull(1))
                {
                    result[reader.GetInt32(0)] = reader.GetString(1);
                }
            }
        }

        return result;
    }

    private static IEnumerable<List<T>> Chunk<T>(List<T> source, int size)
    {
        for (var i = 0; i < source.Count; i += size)
        {
            yield return source.GetRange(i, Math.Min(size, source.Count - i));
        }
    }

    private sealed record PlanInput(
        PlanAggregateRow Row,
        List<RecipeMaterial> Recipe,
        List<PlanMaterialNeed> Shortages,
        List<PlanMaterialNeed> ScienceNeeds);




    /// <summary>Add one material need to the per-hangar accumulator.</summary>
    /// <param name="groupNeed">Accumulator keyed by hangar id (0 means unassigned).</param>
    /// <param name="hangarId">Hangar id; null means unassigned.</param>
    /// <param name="typeId">Material type id.</param>
    /// <param name="quantity">Quantity to add.</param>
    /// <remarks>
    /// Null folds to 0 because the domain API keys by <c>int?</c> and a
    /// <c>Dictionary&lt;int?, ...&gt;</c> local cannot exist here (CS8714). Both values
    /// mean the same thing at accumulation time: no specific hangar.
    /// </remarks>
    private static void Accumulate(
        Dictionary<int, Dictionary<int, double>> groupNeed,
        int? hangarId,
        int typeId,
        double quantity)
    {
        var key = hangarId ?? 0;
        if (!groupNeed.TryGetValue(key, out var bucket))
        {
            bucket = [];
            groupNeed[key] = bucket;
        }

        bucket[typeId] = bucket.TryGetValue(typeId, out var existing) ? existing + quantity : quantity;
    }

}