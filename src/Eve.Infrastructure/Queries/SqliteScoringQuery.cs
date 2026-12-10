using Eve.Application.Queries;
using Eve.Domain.Scoring;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>Manufacturable-item scan (SQLite).</summary>
/// <remarks>
/// <para>
/// Three reads and then pure arithmetic: recipes from the blueprint database, prices and
/// names from the reference and market databases, then one domain call per blueprint.
/// </para>
/// <para>
/// 4,805 manufacturing blueprints exist here, so the reads are batched rather than done
/// per item -- one query each for recipes, prices and names.
/// </para>
/// </remarks>
public sealed class SqliteScoringQuery : IScoringQuery
{
    private readonly EveDatabase _database;
    private readonly Eve.Application.Settings.IHangarConfigService? _hangars;
    private readonly Eve.Application.Settings.IAppSettingsStore? _settings;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database gateway.</param>
    /// <param name="hangars">Hangar configuration for structure bonuses; null scores at the NPC baseline.</param>
    /// <param name="settings">App settings that name the default material hangar.</param>
    public SqliteScoringQuery(
        EveDatabase database,
        Eve.Application.Settings.IHangarConfigService? hangars = null,
        Eve.Application.Settings.IAppSettingsStore? settings = null)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
        _hangars = hangars;
        _settings = settings;
    }

    /// <inheritdoc />
    public IReadOnlyList<ScoredItemRow> Scan(ScoringParams? parameters = null)
    {
        var options = parameters ?? new ScoringParams();
        var rows = new List<ScoredItemRow>();

        try
        {
            using var scope = _database.AcquireReadOnly(
                DatabaseAlias.Blueprint, DatabaseAlias.Market, DatabaseAlias.Ref);

            var recipes = LoadRecipes(scope);
            if (recipes.Count == 0)
            {
                return rows;
            }

            var snapshot = LoadPrices(scope, options);
            var prices = snapshot.Prices;
            var names = LoadNames(scope);
            var volumes = LoadVolumes(scope, options.RegionId);
            var costs = LoadSystemCosts(scope, options.RegionId);
            var provider = new DictionaryPriceProvider(prices, snapshot.Adjusted, volumes, costs);

            // 建筑加成取用户真实配置：在莱塔卢里造和在 NPC 站里造，成本不一样，
            // 用 1.0 会把所有建筑用户的材料成本算高。
            var multipliers = _hangars?.GetMultipliers(_settings?.Load().DefaultMaterialHangarId)
                ?? Eve.Application.Settings.HangarMultipliers.Unconfigured;

            foreach (var recipe in recipes.Values)
            {
                if (!prices.TryGetValue(recipe.ProductTypeId, out var productPrice) || productPrice <= 0)
                {
                    // 产物没有价就没法评分。按 0 分会把它排到最前，比不显示更糟。
                    continue;
                }

                var materials = new List<Material>(recipe.Materials.Count);
                foreach (var (typeId, quantity, waste) in recipe.Materials)
                {
                    materials.Add(new Material(
                        typeId,
                        names.TryGetValue(typeId, out var materialName) ? materialName : typeId.ToString(System.Globalization.CultureInfo.InvariantCulture),
                        quantity,
                        waste));
                }

                var blueprint = new BlueprintRecipe(
                    recipe.ProductTypeId,
                    recipe.BlueprintTypeId,
                    recipe.ProdQty,
                    recipe.BaseTime,
                    materials);

                try
                {
                    var score = ScoringFormulas.CalcManufacturingScore(new ManufacturingParameters(
                        Recipe: blueprint,
                        ProductPrice: productPrice,
                        Prices: provider,
                        ResearchCost: 0,
                        CharacterConfig: null,
                        MaterialSourceHub: "jita",
                        SellHub: "jita",
                        MaterialPriceType: options.MaterialPriceType,
                        BlueprintMe: options.MeLevel,
                        BlueprintTe: 0,
                        SystemId: null,
                        StructureBonus: 1.0,
                        StructureTimeMod: 1.0,
                        StructureMaterialSaving: multipliers.Material,
                        FacilityTaxPercent: multipliers.TaxFraction * 100.0,
                        IsAlpha: false));

                    rows.Add(new ScoredItemRow(
                        recipe.BlueprintTypeId,
                        recipe.ProductTypeId,
                        names.TryGetValue(recipe.ProductTypeId, out var productName)
                            ? productName
                            : recipe.ProductTypeId.ToString(System.Globalization.CultureInfo.InvariantCulture),
                        score.Score,
                        score.ProfitPerRun,
                        score.MarginPercent,
                        score.IskPerHour,
                        score.CostPerUnit,
                        score.OutputQuantity,
                        score.Status));
                }
                catch (ArgumentException)
                {
                    // 单张蓝图的配方数据有问题（例如零产出）不该让整轮扫描失败。
                }
            }
        }
        catch (SqliteException)
        {
            return rows;
        }

        rows.Sort((left, right) => right.Score.CompareTo(left.Score));
        return rows.Count <= options.MaxResults ? rows : [.. rows.Take(options.MaxResults)];
    }

    /// <summary>Every manufacturing recipe with its materials.</summary>
    private static Dictionary<int, RawRecipe> LoadRecipes(EveConnectionScope scope)
    {
        var recipes = new Dictionary<int, RawRecipe>();

        using (var command = scope.CreateCommand(
            "SELECT p.blueprint_type_id, p.product_type_id, MAX(COALESCE(p.quantity, 1)), " +
            "       COALESCE(a.time, 0) " +
            "FROM blueprint_products p " +
            "LEFT JOIN blueprint_activities a " +
            "       ON a.blueprint_type_id = p.blueprint_type_id AND a.activity = p.activity " +
            "WHERE p.activity = 'manufacturing' " +
            "GROUP BY p.blueprint_type_id, p.product_type_id"))
        using (var reader = command.ExecuteReader())
        {
            while (reader.Read())
            {
                var blueprintTypeId = reader.GetInt32(0);
                recipes[blueprintTypeId] = new RawRecipe(
                    blueprintTypeId,
                    reader.IsDBNull(1) ? 0 : reader.GetInt32(1),
                    reader.IsDBNull(2) ? 1 : Math.Max(1, reader.GetInt32(2)),
                    reader.IsDBNull(3) ? 0 : (int)reader.GetInt64(3),
                    []);
            }
        }

        using (var command = scope.CreateCommand(
            "SELECT blueprint_type_id, material_type_id, COALESCE(quantity, 0), COALESCE(wastefactor, 10) " +
            "FROM blueprint_materials WHERE activity = 'manufacturing'"))
        using (var reader = command.ExecuteReader())
        {
            while (reader.Read())
            {
                if (recipes.TryGetValue(reader.GetInt32(0), out var recipe))
                {
                    recipe.Materials.Add((
                        reader.GetInt32(1),
                        reader.IsDBNull(2) ? 0 : reader.GetInt32(2),
                        reader.IsDBNull(3) ? 10 : reader.GetInt32(3)));
                }
            }
        }

        return recipes;
    }

    /// <summary>Prices for the chosen quotes, limited to types with a positive value.</summary>
    private static PriceSnapshot LoadPrices(EveConnectionScope scope, ScoringParams options)
    {
        var prices = new Dictionary<int, double>();
        var adjusted = new Dictionary<int, double>();
        var column = string.Equals(options.ProductPriceType, "buy", StringComparison.OrdinalIgnoreCase)
            ? "buy_price"
            : "sell_price";

        // 列名来自固定枚举，这里先映射成常量再拼进 SQL，不接受外部字符串。
        using var command = scope.CreateCommand(
            "SELECT type_id, buy_price, sell_price, adjusted_price FROM market_prices WHERE region_id = $region");
        command.Parameters.AddWithValue("$region", options.RegionId);

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            var sell = reader.IsDBNull(2) ? 0 : reader.GetDouble(2);
            var buy = reader.IsDBNull(1) ? 0 : reader.GetDouble(1);
            var value = string.Equals(column, "buy_price", StringComparison.Ordinal) ? buy : sell;

            var typeId = reader.GetInt32(0);
            if (value > 0)
            {
                prices[typeId] = value;
            }

            if (!reader.IsDBNull(3))
            {
                adjusted[typeId] = reader.GetDouble(3);
            }
        }

        return new PriceSnapshot(prices, adjusted);
    }

    /// <summary>Average daily traded volume per type over the recent window.</summary>
    /// <param name="scope">Read-only scope.</param>
    /// <param name="regionId">Region.</param>
    /// <returns>Type id to average volume.</returns>
    /// <remarks>
    /// <para>
    /// 30 days: long enough to smooth out a quiet week, short enough that an item nobody
    /// has bought since the last patch does not inherit an old boom.
    /// </para>
    /// <para>
    /// The window also decides the query cost. Grouping price_history over 90 days for one
    /// region meant a temp B-tree over ~270,000 rows and pushed the whole scan past the
    /// two-second target; 30 days is a quarter of that and still a fair average.
    /// </para>
    /// </remarks>
    private static Dictionary<int, double> LoadVolumes(EveConnectionScope scope, int regionId)
    {
        var volumes = new Dictionary<int, double>();
        using var command = scope.CreateCommand(
            "SELECT type_id, AVG(volume) FROM price_history " +
            "WHERE region_id = $region AND date >= date('now', '-30 days') GROUP BY type_id");
        command.Parameters.AddWithValue("$region", regionId);

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            if (!reader.IsDBNull(1))
            {
                volumes[reader.GetInt32(0)] = reader.GetDouble(1);
            }
        }

        return volumes;
    }

    /// <summary>Manufacturing cost indices by solar system.</summary>
    /// <param name="scope">Read-only scope.</param>
    /// <param name="regionId">Unused; kept so the loader has one signature.</param>
    /// <returns>System id to cost index.</returns>
    private static Dictionary<int, double> LoadSystemCosts(EveConnectionScope scope, int regionId)
    {
        _ = regionId;
        var costs = new Dictionary<int, double>();
        using var command = scope.CreateCommand(
            "SELECT solar_system_id, cost_index FROM industry_system_costs WHERE activity = 'manufacturing'");

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            if (!reader.IsDBNull(1))
            {
                costs[reader.GetInt32(0)] = reader.GetDouble(1);
            }
        }

        return costs;
    }

    /// <summary>Chinese names for every item.</summary>
    private static Dictionary<int, string> LoadNames(EveConnectionScope scope)
    {
        var names = new Dictionary<int, string>();
        using var command = scope.CreateCommand("SELECT type_id, zh_name FROM item");
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            if (!reader.IsDBNull(1))
            {
                var name = reader.GetString(1);
                if (name.Length > 0)
                {
                    names[reader.GetInt32(0)] = name;
                }
            }
        }

        return names;
    }

    private sealed record RawRecipe(
        int BlueprintTypeId,
        int ProductTypeId,
        int ProdQty,
        int BaseTime,
        List<(int TypeId, int Quantity, int Wastefactor)> Materials);

    /// <summary>Loaded price columns for one region.</summary>
    private sealed record PriceSnapshot(
        Dictionary<int, double> Prices,
        Dictionary<int, double> Adjusted);

    /// <summary>Reads prices, volumes and cost indices out of the already-loaded tables.</summary>
    /// <remarks>
    /// Everything is preloaded because the scan touches thousands of types; a per-item
    /// query would multiply that into thousands of round trips.
    /// </remarks>
    private sealed class DictionaryPriceProvider(
        Dictionary<int, double> prices,
        Dictionary<int, double> adjusted,
        Dictionary<int, double> volumes,
        Dictionary<int, double> costs) : IPriceProvider
    {
        public double? GetPrice(int typeId, string priceType, string? hub = null)
            => prices.TryGetValue(typeId, out var value) ? value : null;

        public int GetVolume(int typeId, string volType = "total", string? hub = null)
            => volumes.TryGetValue(typeId, out var value) ? (int)Math.Round(value) : 0;

        public double? GetAdjustedPrice(int typeId)
            => adjusted.TryGetValue(typeId, out var value) ? value : null;

        public double GetSystemCostIndex(int? systemId, string activity = "manufacturing", string hub = "Jita")
        {
            if (systemId is { } id && costs.TryGetValue(id, out var exact))
            {
                return exact;
            }

            // 没有具体星系时取全表均值，而不是 0 —— 0 会把就业费用算成免费，
            // 让每件商品的利润虚高。
            return costs.Count == 0 ? 0.05 : costs.Values.Average();
        }
    }
}