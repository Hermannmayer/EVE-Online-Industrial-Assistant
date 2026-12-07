using Eve.Application.Queries;
using Eve.Domain.Planning;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>蓝图经济指标的 SQLite 实现。**只读**。</summary>
/// <remarks>
/// <para>
/// 口径照搬 v1 <c>inventory_bridge._calc_economics</c>：
/// </para>
/// <list type="number">
/// <item><description>材料成本 = Σ(材料量 × 材料单价 × 材料倍率)，**只累加有价的材料**。</description></item>
/// <item><description>销售收入 = 产物单价 × 产物倍率 × 单轮产出数。</description></item>
/// <item><description>利润率 = (收入 − 成本) / 成本 × 100，**成本或收入任一缺失则为 null**。</description></item>
/// </list>
/// <para>
/// 材料与产物走**两条独立的批量查询**：它们的价格类型可能不同（一个买单价、一个卖单价），
/// 合成一次会把其中一侧算错 —— v1 的注释专门写了这一点。
/// </para>
/// <para>
/// 「只有部分材料有价」时 v1 仍然累加（<c>if mat_prices.get(mid)</c> 过滤掉无价材料），
/// 得到的是一个**偏低**的成本。这里照抄该行为而不是判成「缺价算不出」，
/// 因为 v1 就是这样，改了会让成本凭空变成 null。
/// </para>
/// </remarks>
public sealed class SqliteBlueprintEconomicsQuery : IBlueprintEconomicsQuery
{
    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteBlueprintEconomicsQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyDictionary<int, BlueprintEconomics> Compute(
        IEnumerable<int> blueprintTypeIds,
        PriceSettings settings)
    {
        ArgumentNullException.ThrowIfNull(blueprintTypeIds);
        ArgumentNullException.ThrowIfNull(settings);

        var ids = blueprintTypeIds.Distinct().ToArray();
        var result = new Dictionary<int, BlueprintEconomics>();
        if (ids.Length == 0)
        {
            return result;
        }

        using var scope = _database.AcquireReadOnly(
            DatabaseAlias.Blueprint, DatabaseAlias.Market, DatabaseAlias.Ref);

        // 1) 每个蓝图：材料清单 + 产物 + 单轮产出
        var recipes = LoadRecipes(scope, ids);

        // 2) 材料与产物分别批量取价（价格类型可能不同，不能合并成一次查询）
        var materialIds = recipes.Values.SelectMany(r => r.Materials.Select(m => m.TypeId)).Distinct().ToArray();
        var productIds = recipes.Values.Where(r => r.ProductTypeId is not null)
            .Select(r => r.ProductTypeId!.Value).Distinct().ToArray();

        var materialPrices = LoadPrices(
            scope, materialIds, settings.MaterialHub, settings.MaterialPriceType);
        var productPrices = LoadPrices(
            scope, productIds, settings.ProductHub, settings.ProductPriceType);

        // 3) 按 v1 口径组装
        foreach (var (blueprintTypeId, recipe) in recipes)
        {
            double totalCost = 0;
            foreach (var (materialTypeId, quantity) in recipe.Materials)
            {
                if (!materialPrices.TryGetValue(materialTypeId, out var unitPrice) || unitPrice <= 0)
                {
                    continue;
                }

                totalCost += quantity * unitPrice * settings.MaterialMultiplier;
            }

            double? materialCost = totalCost > 0 ? totalCost : null;

            double? revenue = null;
            if (recipe.ProductTypeId is not null
                && productPrices.TryGetValue(recipe.ProductTypeId.Value, out var productPrice)
                && productPrice > 0)
            {
                revenue = productPrice * settings.ProductMultiplier * Math.Max(1, recipe.ProductQuantity);
            }

            double? margin = null;
            if (materialCost is > 0 && revenue is not null)
            {
                margin = (revenue.Value - materialCost.Value) / materialCost.Value * 100;
            }

            result[blueprintTypeId] = new BlueprintEconomics(
                blueprintTypeId, materialCost, revenue, margin);
        }

        return result;
    }

    private static Dictionary<int, (int? ProductTypeId, int ProductQuantity, List<(int TypeId, int Quantity)> Materials)>
        LoadRecipes(EveConnectionScope scope, int[] blueprintTypeIds)
    {
        var recipes = new Dictionary<int, (int?, int, List<(int, int)>)>();
        foreach (var id in blueprintTypeIds)
        {
            recipes[id] = (null, 1, new List<(int, int)>());
        }

        using var command = scope.CreateCommand(
            "SELECT bp.blueprint_type_id, bp.product_type_id, bp.quantity, " +
            "       bm.material_type_id, bm.quantity " +
            "FROM bp.blueprint_products bp " +
            "LEFT JOIN bp.blueprint_materials bm " +
            "       ON bm.blueprint_type_id = bp.blueprint_type_id " +
            "      AND bm.activity = bp.activity " +
            "WHERE bp.activity = 'manufacturing' AND bp.blueprint_type_id IN (" +
            string.Join(", ", Enumerable.Range(0, blueprintTypeIds.Length).Select(i => "$b" + i)) + ")");

        for (var i = 0; i < blueprintTypeIds.Length; i++)
        {
            command.Parameters.AddWithValue("$b" + i, blueprintTypeIds[i]);
        }

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            var blueprintTypeId = reader.GetInt32(0);
            var current = recipes[blueprintTypeId];
            current.Item1 = reader.IsDBNull(1) ? null : reader.GetInt32(1);
            current.Item2 = reader.IsDBNull(2) ? 1 : Math.Max(1, reader.GetInt32(2));

            if (!reader.IsDBNull(3))
            {
                current.Item3.Add((reader.GetInt32(3), reader.IsDBNull(4) ? 0 : reader.GetInt32(4)));
            }

            recipes[blueprintTypeId] = current;
        }

        return recipes;
    }

    private static Dictionary<int, double> LoadPrices(
        EveConnectionScope scope, int[] typeIds, int regionId, string priceType)
    {
        var prices = new Dictionary<int, double>();
        if (typeIds.Length == 0)
        {
            return prices;
        }

        // 表结构是 (type_id, region_id, buy_price, sell_price, adjusted_price, …)：
        // **没有 average_price / max_price / min_price 三列**，别照其他表的结构猜。
        using var command = scope.CreateCommand(
            "SELECT type_id, buy_price, sell_price " +
            "FROM mkt.market_prices " +
            "WHERE region_id = $region AND type_id IN (" +
            string.Join(", ", Enumerable.Range(0, typeIds.Length).Select(i => "$t" + i)) + ")");
        command.Parameters.AddWithValue("$region", regionId);
        for (var i = 0; i < typeIds.Length; i++)
        {
            command.Parameters.AddWithValue("$t" + i, typeIds[i]);
        }

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            var typeId = reader.GetInt32(0);
            var quote = new MarketQuote(
                Sell: reader.IsDBNull(2) ? 0 : reader.GetDouble(2),
                Buy: reader.IsDBNull(1) ? 0 : reader.GetDouble(1));

            var price = PlanAggregation.ResolvePrice(quote, priceType);
            if (price > 0)
            {
                prices[typeId] = price;
            }
        }

        return prices;
    }
}
