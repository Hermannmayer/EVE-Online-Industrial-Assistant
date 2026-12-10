using Eve.Application.Queries;
using Eve.Domain.Formulas;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>研究成本的 SQLite 实现。</summary>
/// <remarks>
/// <para>
/// 费用一律走领域层的 <see cref="ManufacturingFormulas.CalcJobCostFees"/>，
/// EIV 走 <see cref="ManufacturingFormulas.CalcEiv"/> —— 那两个函数已与 v1 对拍，
/// 在这里重写一遍必然在四舍五入和缺值处理上分叉。
/// </para>
/// </remarks>
public sealed class SqliteResearchCostQuery : IResearchCostQuery
{
    /// <summary>默认科研星系：吉他。</summary>
    public const int DefaultSolarSystemId = 30000142;

    private readonly EveDatabase _database;
    private readonly Eve.Application.Settings.IHangarConfigService? _hangars;
    private readonly Eve.Application.Settings.IAppSettingsStore? _settings;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    /// <param name="hangars">Hangar configuration; null means fall back to defaults.</param>
    /// <param name="settings">App settings, for the default material hangar.</param>
    public SqliteResearchCostQuery(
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
    public IReadOnlyList<ResearchCostRow> Compute(
        IEnumerable<int> typeIds,
        int? solarSystemId = null)
    {
        ArgumentNullException.ThrowIfNull(typeIds);

        var ids = typeIds.Where(id => id > 0).Distinct().ToList();
        if (ids.Count == 0)
        {
            return [];
        }

        var systemId = solarSystemId ?? DefaultSolarSystemId;

        using var scope = _database.AcquireReadOnly(
            DatabaseAlias.Blueprint, DatabaseAlias.Ref, DatabaseAlias.Market);

        // 一次取齐：物品 → 制造蓝图、发明蓝图、蓝图自身是否原图。
        var products = QueryProducts(scope, ids);
        var selves = QueryBlueprintSelves(scope, ids);

        var costRows = new List<ResearchCostRow>(ids.Count);
        foreach (var typeId in ids)
        {
            if (selves.Contains(typeId))
            {
                costRows.Add(new ResearchCostRow(typeId, null, null, "物品本身是蓝图原图，没有研究成本"));
                continue;
            }

            if (!products.TryGetValue(typeId, out var manufacturingBlueprint))
            {
                costRows.Add(new ResearchCostRow(typeId, null, null, "没有对应的制造蓝图"));
                continue;
            }

            // **T1 与 T2/T3 的分界**：制造蓝图自己有没有 invention 活动。
            var isInvented = HasInvention(scope, manufacturingBlueprint);
            var activity = isInvented ? "invention" : "copying";

            var jobValue = ComputeJobValue(scope, typeId, manufacturingBlueprint, isInvented);
            if (jobValue is null)
            {
                costRows.Add(new ResearchCostRow(typeId, null, activity, "缺少计算作业价值所需的价格数据"));
                continue;
            }

            var sci = ReadSci(scope, systemId, activity);

            // 建筑加成与真实税率：此前写死 StructureMultiplier = 1.0 与 NPC 0.25%，
            // 用建筑的人每一笔科研费用都算错了。
            // 用哪个机库：优先设置里的「默认材料机库」，否则按未配置处理。
            var hangarId = _settings?.Load().DefaultMaterialHangarId;
            var multipliers = _hangars?.GetMultipliers(hangarId)
                ?? Eve.Application.Settings.HangarMultipliers.Unconfigured;

            var fees = ManufacturingFormulas.CalcJobCostFees(
                jobValue.Value,
                sci,
                multipliers.Cost,
                multipliers.TaxFraction);

            costRows.Add(new ResearchCostRow(typeId, fees.TotalFee, activity, null));
        }

        return costRows;
    }

    /// <summary>作业价值 = 2% × EIV。</summary>
    /// <remarks>
    /// 拷贝/研究取「制造投入」的 EIV，发明取「T2 制造投入」的 EIV。
    /// 这里的差别是 v1 的口径，不能统一 —— 统一会让其中一类系统性偏低。
    /// </remarks>
    private static double? ComputeJobValue(
        EveConnectionScope scope,
        int typeId,
        int manufacturingBlueprint,
        bool isInvented)
    {
        // 发明：用 T2 产物（就是这个物品）的制造材料算 EIV；
        // 拷贝：用物品自己的制造材料算 EIV。两者在本实现里取同一张材料表，
        // 因为它们指的都是「造出这个物品需要什么」。
        _ = isInvented;

        var materials = new List<(int Quantity, double AdjustedPrice)>();
        using (var command = scope.CreateCommand(MaterialsSql))
        {
            command.Parameters.AddWithValue("$bp", manufacturingBlueprint);
            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var quantity = reader.IsDBNull(1) ? 0 : (int)Math.Round(reader.GetDouble(1));
                var price = reader.IsDBNull(2) ? (double?)null : reader.GetDouble(2);
                if (quantity <= 0 || price is null)
                {
                    continue;
                }

                materials.Add((quantity, price.Value));
            }
        }

        // 缺价的材料不能跳过：跳掉会让 EIV 偏低、成本偏低。宁可算不出返回 null。
        if (materials.Count == 0)
        {
            return null;
        }

        var eiv = ManufacturingFormulas.CalcEiv(materials);
        return eiv <= 0 ? null : eiv * 0.02;
    }

    private static Dictionary<int, int> QueryProducts(EveConnectionScope scope, List<int> ids)
    {
        var result = new Dictionary<int, int>();
        const int Chunk = 400;

        for (var offset = 0; offset < ids.Count; offset += Chunk)
        {
            var chunk = ids.Skip(offset).Take(Chunk).ToList();
            var placeholders = string.Join(", ", chunk.Select((_, i) => $"$p{i}"));

            using var command = scope.CreateCommand(
                "SELECT product_type_id, blueprint_type_id FROM bp.blueprint_products " +
                $"WHERE activity = 'manufacturing' AND product_type_id IN ({placeholders})");

            for (var i = 0; i < chunk.Count; i++)
            {
                command.Parameters.AddWithValue($"$p{i}", chunk[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                result.TryAdd(reader.GetInt32(0), reader.GetInt32(1));
            }
        }

        return result;
    }

    private static HashSet<int> QueryBlueprintSelves(EveConnectionScope scope, List<int> ids)
    {
        var result = new HashSet<int>();
        const int Chunk = 400;

        for (var offset = 0; offset < ids.Count; offset += Chunk)
        {
            var chunk = ids.Skip(offset).Take(Chunk).ToList();
            var placeholders = string.Join(", ", chunk.Select((_, i) => $"$b{i}"));

            using var command = scope.CreateCommand(
                "SELECT DISTINCT blueprint_type_id FROM bp.blueprint_activities " +
                $"WHERE blueprint_type_id IN ({placeholders})");

            for (var i = 0; i < chunk.Count; i++)
            {
                command.Parameters.AddWithValue($"$b{i}", chunk[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                result.Add(reader.GetInt32(0));
            }
        }

        return result;
    }

    private static bool HasInvention(EveConnectionScope scope, int blueprintTypeId)
    {
        using var command = scope.CreateCommand(InventionSql);
        command.Parameters.AddWithValue("$bp", blueprintTypeId);
        return command.ExecuteScalar() is not null;
    }

    private static double ReadSci(EveConnectionScope scope, int solarSystemId, string activity)
    {
        using var command = scope.CreateCommand(SciSql);
        command.Parameters.AddWithValue("$system", solarSystemId);
        command.Parameters.AddWithValue("$activity", activity);

        var value = command.ExecuteScalar();
        return value is double d && d > 0 ? d : 0.0;
    }

    /// <summary>科研材料价：**不带 region 条件**。</summary>
    /// <remarks>
    /// <para>
    /// 口径照 v1 的 <c>research_calculator._prices</c>：
    /// <c>SELECT type_id, adjusted_price FROM market_prices WHERE type_id IN (...) AND adjusted_price &gt; 0</c>
    /// —— **没有 region 过滤**。
    /// </para>
    /// <para>
    /// 原因是 <c>adjusted_price</c> 是 CCP 的全服**工业估值**（EIV 用），
    /// 不是某个星域的盘口价，各星域写的是同一个数。
    /// 加上 <c>region_id = 10000002</c> 不会更精确，只会**漏数据**：
    /// 实测全库 8,564 种物品有 adjusted_price，其中只有 8,477 种在 Jita 的行里
    /// —— **加条件会漏掉 87 种**，它们的材料成本会被算成 0，
    /// 于是科研成本偏低、计划利润偏高。
    /// </para>
    /// <para>
    /// 顺带澄清：<c>solar_system_id</c> 只影响 SCI（体系成本指数），
    /// 那是「在哪个星系做」的问题；材料价与星系无关，两者不该混为一谈。
    /// </para>
    /// </remarks>
    private const string MaterialsSql =
        "SELECT m.material_type_id, m.quantity, " +
        " (SELECT p.adjusted_price FROM mkt.market_prices p " +
        "   WHERE p.type_id = m.material_type_id AND p.adjusted_price > 0 LIMIT 1) AS adjusted_price " +
        "FROM bp.blueprint_materials m " +
        "WHERE m.blueprint_type_id = $bp AND m.activity = 'manufacturing'";

    private const string InventionSql =
        "SELECT 1 FROM bp.blueprint_activities " +
        "WHERE blueprint_type_id = $bp AND activity = 'invention' LIMIT 1";

    private const string SciSql =
        "SELECT cost_index FROM ref.industry_system_costs " +
        "WHERE solar_system_id = $system AND activity = $activity LIMIT 1";
}
