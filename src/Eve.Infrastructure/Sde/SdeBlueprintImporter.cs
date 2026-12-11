using System.Globalization;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;
using YamlDotNet.Core;
using YamlDotNet.Core.Events;

namespace Eve.Infrastructure.Sde;

/// <summary>把 SDE 的 blueprints.yaml 导入 bp 库的三张表。</summary>
public sealed class SdeBlueprintImporter
{
    /// <summary>每批写入条数。</summary>
    public const int BatchSize = 2000;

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

        var products = new List<Row>();
        var materials = new List<Row>();
        var activities = new List<Row>();

        ReadBlueprints(path, products, materials, activities, cancellationToken);

        using var scope = _database.Acquire(DatabaseAlias.Blueprint);
        Execute(scope, "PRAGMA synchronous = NORMAL; PRAGMA temp_store = MEMORY;");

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

    private static void ReadBlueprints(
        string path,
        List<Row> products,
        List<Row> materials,
        List<Row> activities,
        CancellationToken cancellationToken)
    {
        using var reader = new StreamReader(path);
        var parser = new Parser(reader);

        while (parser.MoveNext())
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (parser.Current is MappingStart)
            {
                break;
            }
        }

        if (parser.Current is not MappingStart)
        {
            return;
        }

        while (parser.MoveNext() && parser.Current is not MappingEnd)
        {
            cancellationToken.ThrowIfCancellationRequested();

            if (parser.Current is not Scalar keyScalar
                || !int.TryParse(keyScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var blueprintId))
            {
                if (parser.MoveNext())
                {
                    SkipNode(parser);
                }

                continue;
            }

            if (!parser.MoveNext())
            {
                break;
            }

            if (parser.Current is not MappingStart)
            {
                SkipNode(parser);
                continue;
            }

            var maxLimit = 0;
            var bpActivitiesStartIdx = activities.Count;

            while (parser.MoveNext() && parser.Current is not MappingEnd)
            {
                if (parser.Current is not Scalar propKey)
                {
                    SkipNode(parser);
                    continue;
                }

                var propName = propKey.Value;
                if (!parser.MoveNext())
                {
                    break;
                }

                if (string.Equals(propName, KeyMaxProductionLimit, StringComparison.Ordinal))
                {
                    if (parser.Current is Scalar limitScalar
                        && int.TryParse(limitScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed))
                    {
                        maxLimit = parsed;
                    }
                    else
                    {
                        SkipNode(parser);
                    }
                }
                else if (string.Equals(propName, KeyActivities, StringComparison.Ordinal))
                {
                    ReadActivities(parser, blueprintId, products, materials, activities);
                }
                else
                {
                    SkipNode(parser);
                }
            }

            // Backfill maxLimit in case maxProductionLimit appeared after activities in YAML.
            if (maxLimit != 0)
            {
                for (var i = bpActivitiesStartIdx; i < activities.Count; i++)
                {
                    activities[i] = activities[i] with { Quantity = maxLimit };
                }
            }
        }
    }

    private static void ReadActivities(
        IParser parser,
        int blueprintId,
        List<Row> products,
        List<Row> materials,
        List<Row> activities)
    {
        if (parser.Current is not MappingStart)
        {
            SkipNode(parser);
            return;
        }

        while (parser.MoveNext() && parser.Current is not MappingEnd)
        {
            if (parser.Current is not Scalar actKey)
            {
                SkipNode(parser);
                continue;
            }

            var activity = actKey.Value ?? string.Empty;
            if (!parser.MoveNext())
            {
                break;
            }

            if (parser.Current is not MappingStart)
            {
                SkipNode(parser);
                continue;
            }

            var time = 0;
            while (parser.MoveNext() && parser.Current is not MappingEnd)
            {
                if (parser.Current is not Scalar fieldKey)
                {
                    SkipNode(parser);
                    continue;
                }

                var fieldName = fieldKey.Value;
                if (!parser.MoveNext())
                {
                    break;
                }

                if (string.Equals(fieldName, KeyTime, StringComparison.Ordinal))
                {
                    if (parser.Current is Scalar timeScalar
                        && int.TryParse(timeScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsedTime))
                    {
                        time = parsedTime;
                    }
                    else
                    {
                        SkipNode(parser);
                    }
                }
                else if (string.Equals(fieldName, KeyProducts, StringComparison.Ordinal))
                {
                    CollectSequence(parser, blueprintId, activity, products);
                }
                else if (string.Equals(fieldName, KeyMaterials, StringComparison.Ordinal))
                {
                    CollectSequence(parser, blueprintId, activity, materials);
                }
                else
                {
                    SkipNode(parser);
                }
            }

            activities.Add(new Row(blueprintId, activity, time, 0));
        }
    }

    private static void CollectSequence(
        IParser parser,
        int blueprintId,
        string activity,
        List<Row> target)
    {
        if (parser.Current is not SequenceStart)
        {
            SkipNode(parser);
            return;
        }

        while (parser.MoveNext() && parser.Current is not SequenceEnd)
        {
            if (parser.Current is not MappingStart)
            {
                SkipNode(parser);
                continue;
            }

            int? typeId = null;
            var quantity = 0;

            while (parser.MoveNext() && parser.Current is not MappingEnd)
            {
                if (parser.Current is not Scalar itemKey)
                {
                    SkipNode(parser);
                    continue;
                }

                var key = itemKey.Value;
                if (!parser.MoveNext())
                {
                    break;
                }

                if (string.Equals(key, KeyTypeId, StringComparison.Ordinal))
                {
                    if (parser.Current is Scalar idScalar
                        && int.TryParse(idScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsedId))
                    {
                        typeId = parsedId;
                    }
                    else
                    {
                        SkipNode(parser);
                    }
                }
                else if (string.Equals(key, KeyQuantity, StringComparison.Ordinal))
                {
                    if (parser.Current is Scalar qtyScalar
                        && int.TryParse(qtyScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsedQty))
                    {
                        quantity = parsedQty;
                    }
                    else
                    {
                        SkipNode(parser);
                    }
                }
                else
                {
                    SkipNode(parser);
                }
            }

            if (typeId is { } tid)
            {
                target.Add(new Row(blueprintId, activity, tid, quantity));
            }
        }
    }

    private static void SkipNode(IParser parser)
    {
        if (parser.Current is Scalar)
        {
            return;
        }

        if (parser.Current is not (MappingStart or SequenceStart))
        {
            return;
        }

        var depth = 1;
        while (depth > 0 && parser.MoveNext())
        {
            depth += parser.Current switch
            {
                MappingStart or SequenceStart => 1,
                MappingEnd or SequenceEnd => -1,
                _ => 0,
            };
        }
    }

    /// <summary>分批次写入（复用 Prepared Command）。</summary>
    private static void WriteInBatches(
        EveConnectionScope scope,
        IReadOnlyList<Row> rows,
        string sql,
        CancellationToken cancellationToken)
    {
        if (rows.Count == 0)
        {
            return;
        }

        using var command = scope.CreateCommand(sql);
        var pBp = command.Parameters.Add(ParamBlueprint, SqliteType.Integer);
        var pAct = command.Parameters.Add(ParamActivity, SqliteType.Text);
        var pType = command.Parameters.Add(ParamTypeId, SqliteType.Integer);
        var pQty = command.Parameters.Add(ParamQuantity, SqliteType.Integer);
        command.Prepare();

        for (var offset = 0; offset < rows.Count; offset += BatchSize)
        {
            cancellationToken.ThrowIfCancellationRequested();

            using var transaction = scope.Connection.BeginTransaction();
            command.Transaction = transaction;
            var end = Math.Min(offset + BatchSize, rows.Count);

            for (var i = offset; i < end; i++)
            {
                pBp.Value = rows[i].Blueprint;
                pAct.Value = rows[i].Activity;
                pType.Value = rows[i].TypeId;
                pQty.Value = rows[i].Quantity;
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
