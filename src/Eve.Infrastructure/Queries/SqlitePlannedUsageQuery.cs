using Eve.Application.Queries;
using Eve.Domain.Formulas;
using Eve.Domain.Planning;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>规划占用查询的 SQLite 实现。**只读**。</summary>
/// <remarks>
/// <para>
/// 「规划占用」= 所有**待启动（pending）**计划还需要消耗的该物品数量。算法：
/// </para>
/// <para>
/// **只算 pending，不算在产/待下线**：后者的材料已物理扣减，算进来就是重复计算
/// （详见 <see cref="GetPlannedUsage"/> 里的实测数字）。
/// </para>
/// <list type="number">
/// <item><description>取 pending 计划。**「未完工」不等于「待启动」** —— 这是本条查询曾经的错。</description></item>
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

        // 1) **只取 pending**（待启动的计划才构成「预留」）
        //
        // **v1 的口径**（inventory_manager.py 的原话）：
        //   「pending 为待启动预留；在产/待下线（PLAN_LOCKED）已物理扣减，作核对参考」
        //
        // 也就是说 in_progress / running / ready 的计划**材料已经从库存里扣掉了**，
        // 再把它们算进「规划占用」，就会重复计算：
        //   库存 100、有一条 ready 计划已扣走 80（库存实际只剩 20）
        //   → 按错误口径算「占用 80、库存 20、缺口 60」，用户照着买 60，
        //     而真实缺口是 0 —— 因为那 80 早就扣过了。
        //
        // 实测（8 条计划 = pending 4 / ready 4）：按 v2 原口径算出 27,140 单位缺口，
        // 按 v1 的 pending-only 口径 16 种材料占用**全为 0**。
        var plans = new List<(int TypeId, string? Activity, int Runs, int Parallels, int MeLevel)>();
        using (var planCommand = scope.CreateCommand(
            "SELECT product_type_id, activity, runs, parallels, me_level FROM user.production_plans " +
            "WHERE lower(coalesce(status, '')) = 'pending'"))
        {
            using var reader = planCommand.ExecuteReader();
            while (reader.Read())
            {
                plans.Add((
                    reader.IsDBNull(0) ? 0 : reader.GetInt32(0),
                    reader.IsDBNull(1) ? null : reader.GetString(1),
                    reader.IsDBNull(2) ? 0 : reader.GetInt32(2),
                    reader.IsDBNull(3) ? 1 : reader.GetInt32(3),
                    reader.IsDBNull(4) ? 0 : reader.GetInt32(4)));
            }
        }

        // 2) 逐个产品查配方并累加
        var usage = new Dictionary<int, long>();
        var recipeCache = new Dictionary<int, List<(int MaterialTypeId, int Quantity, int Wastefactor)>>();

        foreach (var plan in plans)
        {
            // runs=0 的产线消耗 0 材料（不兜成 1，见 PlanAggregation.TotalRuns 的注解）。
            if (plan.Runs <= 0 || plan.TypeId == 0)
            {
                continue;
            }

            // production_plans.product_type_id holds **different things per activity**:
            // a manufacturing plan stores the product id (26428, whose blueprint is 26429)
            // while an invention plan stores the blueprint id (26389, whose product is
            // 26388). Reading it as one or the other silently misses half the plans.
            //
            // Only manufacturing consumes materials; invention consumes a blueprint, so it
            // contributes nothing to material demand.
            if (!PlanActivitySemantics.ConsumesMaterials(plan.Activity))
            {
                continue;
            }

            if (!recipeCache.TryGetValue(plan.TypeId, out var materials))
            {
                materials = LoadMaterials(scope, plan.TypeId);
                recipeCache[plan.TypeId] = materials;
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

        // The caller passes a manufacturing plan's type id, which is the **product** id.
        // Resolve it to the blueprint that produces it, then read that blueprint's bill of
        // materials. Skipping the resolution returns nothing at all, which is how this
        // query once reported zero planned usage for plans holding real demand.
        using var command = scope.CreateCommand("""
            SELECT bm.material_type_id, bm.quantity, coalesce(bm.wastefactor, 10)
            FROM bp.blueprint_products p
            JOIN bp.blueprint_materials bm ON bm.blueprint_type_id = p.blueprint_type_id
            WHERE p.product_type_id = $product AND p.activity = 'manufacturing'
              AND bm.activity = 'manufacturing'
            """);
        command.Parameters.AddWithValue("$product", productTypeId);

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            result.Add((reader.GetInt32(0), reader.GetInt32(1), reader.GetInt32(2)));
        }

        return result;
    }
}
