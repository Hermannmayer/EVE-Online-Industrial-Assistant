using Eve.Application.Queries;
using Eve.Domain.Analytics;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Analytics;

/// <summary>库存 → 可开工蓝图反查（v1 <c>services/bom_expander.py::reverse_lookup</c>）。</summary>
/// <remarks>
/// <para>
/// **可开工次数与缺料都调领域层的 <see cref="AiMetrics.RunsPossible"/> / <see cref="AiMetrics.ApplyMe"/>**，
/// 不在这里重算：那两个函数已有黄金向量钉住（含「逐线各自整批取整」这类易错口径），
/// 重算一份必然在某个边界上不同，而这里的数字直接决定用户「以为能做几个」。
/// </para>
/// <para>
/// 查三个库：user（用户持有的蓝图）、bp（配方）、ref（名字）。
/// **缺料清单不夹取**：多出来的显示为负数，与 v1 一致 —— 夹取会让「刚好够」和
/// 「多很多」看起来一样。
/// </para>
/// </remarks>
public sealed class StartableQuery : IStartableQuery
{
    // **必须把 user_blueprints 先聚合成「每张蓝图一行」再 JOIN**。
    // 不聚合的话，同一张蓝图在多个机库里各有一份（本机实测 200 种蓝图里 129 种是多行，
    // 最多的一张有 38 行），与材料表 JOIN 会得到 行数 × 材料数 的笛卡尔积：
    // 缺料清单里同一个材料重复几十次，material_count 从 4 变成 84。
    //
    // ME 取**最大**：用户手里有多份同一蓝图时，好的那张决定「最少要多少料」，
    // 取最小或第一行会让可开工次数偏低 —— 而「能做几个」正是这一栏要回答的。
    // （v1 没有聚合，那是它的一处真实缺陷：单份蓝图时看不出来，多份时数字全错。）
    private const string Sql =
        "SELECT u.blueprint_type_id, u.me_level, u.te_level, p.product_type_id, p.quantity, " +
        "       m.material_type_id, m.quantity " +
        "FROM (" +
        "  SELECT blueprint_type_id, MAX(me_level) AS me_level, MAX(te_level) AS te_level " +
        "  FROM user.user_blueprints GROUP BY blueprint_type_id" +
        ") u " +
        "JOIN bp.blueprint_products p ON p.blueprint_type_id = u.blueprint_type_id AND p.activity = $act " +
        "JOIN bp.blueprint_materials m ON m.blueprint_type_id = u.blueprint_type_id AND m.activity = $act";

    private readonly EveDatabase _database;
    private readonly IItemQuery _items;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    /// <param name="items">物品查询（取名字）。</param>
    public StartableQuery(EveDatabase database, IItemQuery items)
    {
        ArgumentNullException.ThrowIfNull(database);
        ArgumentNullException.ThrowIfNull(items);
        _database = database;
        _items = items;
    }

    /// <inheritdoc />
    public IReadOnlyList<StartableRow> FindStartable(
        IReadOnlyDictionary<int, long> stock,
        int limit = 30,
        string activity = "manufacturing")
    {
        ArgumentNullException.ThrowIfNull(stock);

        if (stock.Count == 0)
        {
            return [];
        }

        // 先按 (蓝图, 产物) 聚合配方需求。
        var plans = new Dictionary<(int Blueprint, int Product), Plan>();

        using (var scope = _database.AcquireReadOnly(
            DatabaseAlias.User, DatabaseAlias.Blueprint, DatabaseAlias.Ref))
        using (var command = scope.CreateCommand(Sql))
        {
            command.Parameters.AddWithValue("$act", activity);

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var blueprintTypeId = reader.GetInt32(0);
                var meLevel = reader.IsDBNull(1) ? 0 : reader.GetInt32(1);
                var productTypeId = reader.GetInt32(3);
                var materialTypeId = reader.GetInt32(5);
                var materialQuantity = reader.IsDBNull(6) ? 0 : reader.GetInt32(6);

                var key = (blueprintTypeId, productTypeId);
                if (!plans.TryGetValue(key, out var plan))
                {
                    plan = new Plan(blueprintTypeId, productTypeId, meLevel);
                    plans[key] = plan;
                }

                plan.Needs.Add((materialTypeId, materialQuantity));
            }
        }

        var rows = new List<StartableRow>(plans.Count);

        foreach (var plan in plans.Values)
        {
            if (plan.Needs.Count == 0)
            {
                continue;
            }

            // 领域层的 RunsPossible 收 int 库存；这里显式转换而不是改它的签名 ——
            // 那个函数已被黄金向量钉住，动签名会牵连一批用例。
            // 库存超过 int.MaxValue 的物品（三钛合金常见）夹到上限：
            // 对「能开几次」这个问题，2e9 与 3e9 都是「管够」。
            var intStock = stock.ToDictionary(
                pair => pair.Key,
                pair => (int)Math.Min(int.MaxValue, Math.Max(0, pair.Value)));

            var runs = AiMetrics.RunsPossible(
                intStock,
                plan.Needs.Select(need => new MaterialNeed(need.TypeId, need.PerRun)).ToList(),
                plan.MeLevel);

            // 缺料：只列真的不够的，数量是「应用 ME 后还差多少」（不夹取，负数表示富余）。
            var missing = new List<MissingMaterial>();
            foreach (var (typeId, perRun) in plan.Needs)
            {
                var applied = AiMetrics.ApplyMe(perRun, plan.MeLevel);
                stock.TryGetValue(typeId, out var owned);
                if (applied > owned)
                {
                    missing.Add(new MissingMaterial(typeId, (int)(applied - owned), ResolveName(typeId)));
                }
            }

            rows.Add(new StartableRow(
                plan.ProductTypeId,
                ResolveName(plan.ProductTypeId),
                plan.BlueprintTypeId,
                runs,
                missing));
        }

        // 可开工次数降序、同名按名字升序：与 v1 的排序一致，
        // 让「现在最能开工的是什么」这个问题的答案稳定。
        return rows
            .OrderByDescending(row => row.Runs)
            .ThenBy(row => row.ProductName, StringComparer.Ordinal)
            .Take(Math.Max(1, limit))
            .ToList();
    }

    private string ResolveName(int typeId)
    {
        var item = _items.Find(typeId);
        if (item is null)
        {
            return typeId.ToString(System.Globalization.CultureInfo.InvariantCulture);
        }

        if (!string.IsNullOrWhiteSpace(item.ZhName))
        {
            return item.ZhName;
        }

        return string.IsNullOrWhiteSpace(item.EnName)
            ? typeId.ToString(System.Globalization.CultureInfo.InvariantCulture)
            : item.EnName;
    }

    /// <summary>一张蓝图的配方需求。</summary>
    private sealed class Plan(int blueprintTypeId, int productTypeId, int meLevel)
    {
        public int BlueprintTypeId { get; } = blueprintTypeId;

        public int ProductTypeId { get; } = productTypeId;

        public int MeLevel { get; } = meLevel;

        public List<(int TypeId, int PerRun)> Needs { get; } = [];
    }
}
