using Eve.Application.Queries;
using Eve.Domain.Formulas;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>规划占用查询的 SQLite 实现。**只读**。</summary>
/// <remarks>
/// <para>
/// 「规划占用」= 所有**未完工**计划还需要消耗的该物品数量。算法：
/// </para>
/// <list type="number">
/// <item><description>取全部未完工计划（status 不在 completed/done）。</description></item>
/// <item><description>对每条计划，按它的 product_type_id 查出制造配方。</description></item>
/// <item><description>每个材料的需求 = <see cref="ManufacturingFormulas.CalcMaterialForRuns"/>
/// × 并行数（**逐线各自整批取整**，见 v1 计划 477 的案例）。</description></item>
/// <item><description>按 type_id 汇总。</description></item>
/// </list>
/// <remarks>
/// 这里刻意**不做库存抵扣**：库存页的「缺口」列自己会算
/// <c>max(0, 规划占用 − 库存)</c>，抵扣写在两处会让人分不清哪个数才是最终结论。
/// </remarks>
/// </remarks>
public sealed class SqlitePlannedUsageQuery : IPlannedUsageQuery
{
    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqlitePlannedUsageQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyDictionary<int, long> GetPlannedUsage()
    {
        // 一次只读作用域同时挂 user（计划）、bp（配方）：跨库 JOIN 是四库 ATTACH 设计的用途。
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User, DatabaseAlias.Blueprint);

        // 1) 取未完工计划
        var plans = new List<(int ProductTypeId, int Runs, int Parallels, int MeLevel)>();
        using (var planCommand = scope.CreateCommand(
            "SELECT product_type_id, runs, parallels, me_level FROM user.production_plans " +
            "WHERE lower(coalesce(status, '')) NOT IN ('completed', 'done')"))
        {
            using var reader = planCommand.ExecuteReader();
            while (reader.Read())
            {
                plans.Add((
                    reader.IsDBNull(0) ? 0 : reader.GetInt32(0),
                    reader.IsDBNull(1) ? 0 : reader.GetInt32(1),
                    reader.IsDBNull(2) ? 1 : reader.GetInt32(2),
                    reader.IsDBNull(3) ? 0 : reader.GetInt32(3)));
            }
        }

        // 2) 逐个产品查配方并累加
        var usage = new Dictionary<int, long>();
        var recipeCache = new Dictionary<int, List<(int MaterialTypeId, int Quantity, int Wastefactor)>>();

        foreach (var plan in plans)
        {
            // runs=0 的产线消耗 0 材料（不兜成 1，见 PlanAggregation.TotalRuns 的注解）。
            if (plan.Runs <= 0 || plan.ProductTypeId == 0)
            {
                continue;
            }

            if (!recipeCache.TryGetValue(plan.ProductTypeId, out var materials))
            {
                materials = LoadMaterials(scope, plan.ProductTypeId);
                recipeCache[plan.ProductTypeId] = materials;
            }

            var parallels = Math.Max(1, plan.Parallels);
            foreach (var material in materials)
            {
                var quantity = (long)ManufacturingFormulas.CalcMaterialForRuns(
                    material.Quantity,
                    plan.MeLevel,
                    plan.Runs,
                    1.0,
                    material.Wastefactor) * parallels;

                usage.TryGetValue(material.MaterialTypeId, out var existing);
                usage[material.MaterialTypeId] = existing + quantity;
            }
        }

        return usage;
    }

    /// <summary>查某个产出物的制造配方材料清单。</summary>
    private static List<(int MaterialTypeId, int Quantity, int Wastefactor)> LoadMaterials(
        EveConnectionScope scope,
        int productTypeId)
    {
        var result = new List<(int, int, int)>();

        using var command = scope.CreateCommand(
            "SELECT bm.material_type_id, bm.quantity, coalesce(bm.wastefactor, 10) " +
            "FROM bp.blueprint_products p " +
            "JOIN bp.blueprint_materials bm ON bm.blueprint_type_id = p.blueprint_type_id " +
            "  AND bm.activity = p.activity " +
            "WHERE p.product_type_id = $product AND p.activity = 'manufacturing'");
        command.Parameters.AddWithValue("$product", productTypeId);

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            result.Add((reader.GetInt32(0), reader.GetInt32(1), reader.GetInt32(2)));
        }

        return result;
    }
}
