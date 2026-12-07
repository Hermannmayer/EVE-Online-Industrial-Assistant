using System.Globalization;
using Eve.Infrastructure.Data;
using YamlDotNet.RepresentationModel;

namespace Eve.Infrastructure.Sde;

/// <summary>把 SDE 的 blueprints.yaml 导入 bp 库的三张表。</summary>
/// <remarks>
/// <para>
/// SDE 结构：蓝图 → activities → {manufacturing, reaction, invention, copying,
/// research_material, research_time} → {materials, products, time}。
/// 三张目标表分别承接产物、材料、活动时长。
/// </para>
/// <para>
/// **wastefactor 写 10**：SDE 的 blueprints.yaml 不提供这个字段，而表 DDL 默认值就是 10。
/// 写 0 会让 ApplyMe 少算废料、成本系统性偏低 —— 这是「用 0 冒充未知」的陷阱。
/// </para>
/// <para>
/// **每批提交**：单事务持锁数秒会让并行初始化撞 database is locked。
/// </para>
/// </remarks>
public sealed class SdeBlueprintImporter
{
    /// <summary>每批写入条数。</summary>
    public const int BatchSize = 500;

    /// <summary>SDE 不提供 wastefactor，用表 DDL 的默认值。</summary>
    public const int DefaultWasteFactor = 10;

    private readonly EveDatabase _database;

    /// <summary>创建导入器。</summary>
    /// <param name="database">连接工厂。bp 库需要可写。</param>
    public SdeBlueprintImporter(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <summary>导入蓝图数据。</summary>
    /// <param name="sdeRoot">解压后的 SDE 根目录。</param>
    /// <param name="progress">进度回调；可选。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>导入统计。</returns>
    /// <remarks>副作用：写 bp 库的三张蓝图表。</remarks>
    public SdeBlueprintImportResult Import(
        string sdeRoot,
        IProgress<double>? progress = null,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(sdeRoot);

        var path = FindFile(sdeRoot, BlueprintsFile);
        if (path is null)
        {
            return SdeBlueprintImportResult.Empty;
        }

        using var reader = new StreamReader(path);
        var yaml = new YamlStream();
        yaml.Load(reader);

        if (yaml.Documents.Count == 0 || yaml.Documents[0].RootNode is not YamlMappingNode root)
        {
            return SdeBlueprintImportResult.Empty;
        }

        var products = new List<Row>();
        var materials = new List<Row>();
        var activities = new List<Row>();

        foreach (var entry in root.Children)
        {
            cancellationToken.ThrowIfCancellationRequested();

            if (entry.Key is not YamlScalarNode keyNode
                || !int.TryParse(keyNode.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var blueprintId)
                || entry.Value is not YamlMappingNode body)
            {
                continue;
            }

            var maxLimit = ReadInt(body, KeyMaxProductionLimit) ?? 0;

            if (!body.Children.TryGetValue(new YamlScalarNode(KeyActivities), out var activitiesNode)
                || activitiesNode is not YamlMappingNode activitiesMap)
            {
                continue;
            }

            foreach (var activityEntry in activitiesMap.Children)
            {
                if (activityEntry.Key is not YamlScalarNode activityKey
                    || activityEntry.Value is not YamlMappingNode activityBody)
                {
                    continue;
                }

                var activity = activityKey.Value ?? string.Empty;
                activities.Add(new Row(blueprintId, activity, ReadInt(activityBody, KeyTime) ?? 0, maxLimit));

                CollectSequence(activityBody, KeyProducts, blueprintId, activity, products);
                CollectSequence(activityBody, KeyMaterials, blueprintId, activity, materials);
            }
        }

        using var scope = _database.Acquire(DatabaseAlias.Blueprint);

        // **先清空再写**：SDE 是蓝图权威来源，过期行留着会让 BOM 展开到已不存在的配方。
        Execute(scope, DeleteProducts);
        Execute(scope, DeleteMaterials);
        Execute(scope, DeleteActivities);

        WriteInBatches(scope, products, InsertProducts, cancellationToken);
        WriteInBatches(scope, materials, InsertMaterials, cancellationToken);
        WriteInBatches(scope, activities, InsertActivities, cancellationToken);

        progress?.Report(1.0);
        return new SdeBlueprintImportResult(products.Count, materials.Count, activities.Count);
    }

    /// <summary>读 materials 或 products 数组。</summary>
    private static void CollectSequence(
        YamlMappingNode activityBody,
        string key,
        int blueprintId,
        string activity,
        List<Row> target)
    {
        if (!activityBody.Children.TryGetValue(new YamlScalarNode(key), out var node)
            || node is not YamlSequenceNode list)
        {
            return;
        }

        foreach (var item in list.Children)
        {
            if (item is YamlMappingNode row && ReadInt(row, KeyTypeId) is { } typeId)
            {
                target.Add(new Row(blueprintId, activity, typeId, ReadInt(row, KeyQuantity) ?? 0));
            }
        }
    }

    /// <summary>分批次写入。</summary>
    private static void WriteInBatches(
        EveConnectionScope scope,
        IReadOnlyList<Row> rows,
        string sql,
        CancellationToken cancellationToken)
    {
        for (var offset = 0; offset < rows.Count; offset += BatchSize)
        {
            cancellationToken.ThrowIfCancellationRequested();

            using var transaction = scope.Connection.BeginTransaction();
            var end = Math.Min(offset + BatchSize, rows.Count);

            for (var i = offset; i < end; i++)
            {
                using var command = scope.CreateCommand(sql);
                command.Transaction = transaction;
                command.Parameters.AddWithValue(ParamBlueprint, rows[i].Blueprint);
                command.Parameters.AddWithValue(ParamActivity, rows[i].Activity);
                command.Parameters.AddWithValue(ParamTypeId, rows[i].TypeId);
                command.Parameters.AddWithValue(ParamQuantity, rows[i].Quantity);
                command.ExecuteNonQuery();
            }

            transaction.Commit();
        }
    }

    private static void Execute(EveConnectionScope scope, string sql)
    {
        using var command = scope.CreateCommand(sql);
        command.ExecuteNonQuery();
    }

    /// <summary>找文件；新版在 fsd/ 下，老版在根目录。</summary>
    private static string? FindFile(string root, string fileName)
    {
        foreach (var candidate in new[]
        {
            Path.Combine(root, DirFsd, fileName),
            Path.Combine(root, fileName),
        })
        {
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }

        return null;
    }

    private static int? ReadInt(YamlMappingNode body, string key)
    {
        if (!body.Children.TryGetValue(new YamlScalarNode(key), out var node)
            || node is not YamlScalarNode scalar
            || scalar.Value is not { } text)
        {
            return null;
        }

        return int.TryParse(text, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value)
            ? value
            : null;
    }

    private const string BlueprintsFile = "blueprints.yaml";
    private const string DirFsd = "fsd";
    private const string KeyActivities = "activities";
    private const string KeyProducts = "products";
    private const string KeyMaterials = "materials";
    private const string KeyTime = "time";
    private const string KeyTypeId = "typeID";
    private const string KeyQuantity = "quantity";
    private const string KeyMaxProductionLimit = "maxProductionLimit";
    private const string ParamBlueprint = "$a";
    private const string ParamActivity = "$b";
    private const string ParamTypeId = "$c";
    private const string ParamQuantity = "$d";

    private const string DeleteProducts = "DELETE FROM bp.blueprint_products";
    private const string DeleteMaterials = "DELETE FROM bp.blueprint_materials";
    private const string DeleteActivities = "DELETE FROM bp.blueprint_activities";
    private const string InsertProducts =
        "INSERT INTO bp.blueprint_products (blueprint_type_id, activity, product_type_id, quantity) " +
        "VALUES ($a, $b, $c, $d)";
    private const string InsertMaterials =
        "INSERT INTO bp.blueprint_materials (blueprint_type_id, activity, material_type_id, quantity, wastefactor) " +
        "VALUES ($a, $b, $c, $d, 10)";
    private const string InsertActivities =
        "INSERT INTO bp.blueprint_activities (blueprint_type_id, activity, time, max_production_limit) " +
        "VALUES ($a, $b, $c, $d)";

    /// <summary>一行待写入的蓝图数据。</summary>
    /// <param name="Blueprint">蓝图 type_id。</param>
    /// <param name="Activity">活动名。</param>
    /// <param name="TypeId">产物/材料 type_id。</param>
    /// <param name="Quantity">数量或时长。</param>
    private readonly record struct Row(int Blueprint, string Activity, int TypeId, int Quantity);
}

/// <summary>蓝图导入的统计。</summary>
/// <param name="Products">产物行数。</param>
/// <param name="Materials">材料行数。</param>
/// <param name="Activities">活动行数。</param>
public sealed record SdeBlueprintImportResult(int Products, int Materials, int Activities)
{
    /// <summary>没有导入任何数据。</summary>
    public static SdeBlueprintImportResult Empty { get; } = new(0, 0, 0);
}
