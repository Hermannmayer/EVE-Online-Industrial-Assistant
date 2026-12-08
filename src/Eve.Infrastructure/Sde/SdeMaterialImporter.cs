using System.Globalization;
using Eve.Infrastructure.Data;
using YamlDotNet.RepresentationModel;

namespace Eve.Infrastructure.Sde;

/// <summary>把 SDE 的 fsd/typeMaterials.yaml 导入 ref 库的 reprocessing_materials 表。</summary>
/// <remarks>
/// <para>
/// **这张表回答「这个东西拆了能得到什么」**，是回收业计算的基础。
/// 数据源结构是 <c>物品 id → materials: [{materialTypeID, quantity}]</c>：
/// 顶层是 id 映射（不是列表），每个条目下挂一个材料序列。
/// </para>
/// <para>
/// **表名不是 type_materials**：v1 的 <c>docs/dev/data.md</c> 里写的是 <c>type_materials</c>，
/// 但那个表在 v1 的 schema 里已经不存在了（重构后改名为 <c>reprocessing_materials</c>）。
/// 照着旧文档写会得到 <c>no such table</c> —— 编译期完全正常，只有真正跑一次才会暴露。
/// 本次已对参考库 <c>sqlite_master</c> 逐表核实过，实际表名是 <c>reprocessing_materials</c>。
/// </para>
/// <para>
/// **quantity 是「不含回收率的基准量」**，不是实际产出：
/// 实际产出 = quantity × 回收率（设施、技能、装备一起决定）。所以这里**不做任何按回收率的换算**。
/// 把换算写进导入器会让表变成「某个特定角色视角下的产出」，
/// 而回收率是随角色变化的，那样存进去的数字对别的角色就是错的。
/// </para>
/// <para>
/// **每批提交，不攒到最后**：照抄 item / station / blueprint 导入器的理由 ——
/// 单事务持有写锁数秒会让并行初始化的其它步骤撞 <c>database is locked</c>。
/// 46,389 行按 500 一批是 93 个事务，每个都是百毫秒级。
/// </para>
/// </remarks>
public sealed class SdeMaterialImporter
{
    /// <summary>每批写入条数。</summary>
    public const int BatchSize = 500;

    private readonly EveDatabase _database;

    /// <summary>创建导入器。</summary>
    /// <param name="database">连接工厂。**ref 库需要可写**。</param>
    public SdeMaterialImporter(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <summary>从解压目录导入回收配方。</summary>
    /// <param name="sdeRoot">解压后的 SDE 根目录。</param>
    /// <param name="progress">进度回调（0–1）；可选。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>导入统计。</returns>
    /// <remarks>副作用：写 ref 库的 reprocessing_materials 表。</remarks>
    public SdeMaterialImportResult Import(
        string sdeRoot,
        IProgress<double>? progress = null,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(sdeRoot);

        var path = FindFile(sdeRoot, MaterialsFile);
        if (path is null)
        {
            // 文件缺失不抛异常：与其它导入器一致，一条导入失败不该让整轮 SDE 导入白做。
            // 调用方看到 0 条就知道这一步没成。
            return SdeMaterialImportResult.Empty;
        }

        var (rows, itemsWithRecipe) = ReadRows(path, cancellationToken);

        if (rows.Count == 0)
        {
            return SdeMaterialImportResult.Empty;
        }

        using var scope = _database.Acquire(DatabaseAlias.Ref);

        // **用 INSERT OR REPLACE 而不是先清表**：主键是 (type_id, material_type_id)，
        // 重复导入自然覆盖。先清表会在中途失败时把整张表留空 —— 比「留着旧数据」糟得多。
        //
        // 代价说清楚：如果某个物品在新版 SDE 里被**删掉了配方**，
        // 它在本地的旧行不会自动消失（INSERT OR REPLACE 只能覆盖不能删除）。
        // 但那 300 个「空 materials 列表」的物品本来就没有行要写，
        // 属于「没配方」而非「配方被删」，因此全量清表带来的风险大于收益。
        for (var offset = 0; offset < rows.Count; offset += BatchSize)
        {
            cancellationToken.ThrowIfCancellationRequested();

            using var transaction = scope.Connection.BeginTransaction();
            var end = Math.Min(offset + BatchSize, rows.Count);

            for (var i = offset; i < end; i++)
            {
                var row = rows[i];

                using var command = scope.CreateCommand(InsertSql);
                command.Transaction = transaction;
                command.Parameters.AddWithValue(ParamTypeId, row.TypeId);
                command.Parameters.AddWithValue(ParamMaterialTypeId, row.MaterialTypeId);
                command.Parameters.AddWithValue(ParamQuantity, row.Quantity);
                command.ExecuteNonQuery();
            }

            transaction.Commit();
            progress?.Report((double)end / rows.Count);
        }

        progress?.Report(1.0);
        return new SdeMaterialImportResult(rows.Count, itemsWithRecipe);
    }

    /// <summary>把 YAML 读成待写入的行。</summary>
    /// <param name="path">typeMaterials.yaml 的完整路径。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>材料行，以及有配方的物品数。</returns>
    /// <remarks>
    /// 文件 2.1 MB / 112,232 行，整份读进内存是可行的（与 typeDogma 那种 26 MB 的不同）。
    /// 这里一次性解析完再写库，而不是边读边写 —— 解析失败时连一行都不会落到库里。
    /// </remarks>
    private static (List<Row> Rows, int ItemsWithRecipe) ReadRows(
        string path,
        CancellationToken cancellationToken)
    {
        var rows = new List<Row>();
        var itemsWithRecipe = 0;

        using var reader = new StreamReader(path);
        var yaml = new YamlStream();
        yaml.Load(reader);

        if (yaml.Documents.Count == 0 || yaml.Documents[0].RootNode is not YamlMappingNode root)
        {
            return (rows, itemsWithRecipe);
        }

        foreach (var entry in root.Children)
        {
            cancellationToken.ThrowIfCancellationRequested();

            if (entry.Key is not YamlScalarNode keyNode
                || !int.TryParse(keyNode.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId)
                || entry.Value is not YamlMappingNode body)
            {
                continue;
            }

            if (!body.Children.TryGetValue(new YamlScalarNode(KeyMaterials), out var materialsNode)
                || materialsNode is not YamlSequenceNode materials)
            {
                // 实测有 300 个物品是空 materials 列表（不是缺字段）。
                // 它们就是「拆不出东西」，**不写任何行** —— 写一行 quantity=0 的假配方
                // 会让回收计算把「拆不出」和「能拆出 0 个」当成同一件事。
                continue;
            }

            var added = 0;
            foreach (var item in materials.Children)
            {
                if (item is not YamlMappingNode row
                    || ReadInt(row, KeyMaterialTypeId) is not { } materialTypeId
                    || ReadInt(row, KeyQuantity) is not { } quantity)
                {
                    continue;
                }

                rows.Add(new Row(typeId, materialTypeId, quantity));
                added++;
            }

            if (added > 0)
            {
                itemsWithRecipe++;
            }
        }

        return (rows, itemsWithRecipe);
    }

    /// <summary>找文件；新版在 fsd/ 下，老版在根目录。</summary>
    /// <param name="root">SDE 根目录。</param>
    /// <param name="fileName">文件名。</param>
    /// <returns>存在的路径；都不存在时返回 null。</returns>
    /// <remarks>
    /// 两个位置都试：新版 SDE 把 fsd 类文件放在 <c>fsd/</c> 子目录，老版直接放根目录。
    /// 只认一个位置会在换 SDE 版本时静默导入 0 条。
    /// </remarks>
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

    private const string MaterialsFile = "typeMaterials.yaml";
    private const string DirFsd = "fsd";
    private const string KeyMaterials = "materials";
    private const string KeyMaterialTypeId = "materialTypeID";
    private const string KeyQuantity = "quantity";
    private const string ParamTypeId = "$a";
    private const string ParamMaterialTypeId = "$b";
    private const string ParamQuantity = "$c";

    private const string InsertSql =
        "INSERT OR REPLACE INTO ref.reprocessing_materials (type_id, material_type_id, quantity) " +
        "VALUES ($a, $b, $c)";

    /// <summary>一行回收配方。</summary>
    /// <param name="TypeId">被回收的物品 type_id。</param>
    /// <param name="MaterialTypeId">产出的材料 type_id。</param>
    /// <param name="Quantity">不含回收率的基准数量。</param>
    private readonly record struct Row(int TypeId, int MaterialTypeId, int Quantity);
}

/// <summary>回收配方导入的统计。</summary>
/// <param name="Rows">写入的材料行数。</param>
/// <param name="ItemsWithRecipe">有回收配方的物品数（不含 materials 为空的条目）。</param>
/// <remarks>
/// 两个数字分开报是有意义的：行数对了但物品数不对，说明有物品的材料列表被读错
/// （例如某个条目被解析成 0 行），只报行数会把这个差别掩盖掉。
/// </remarks>
public sealed record SdeMaterialImportResult(int Rows, int ItemsWithRecipe)
{
    /// <summary>没有导入任何数据。</summary>
    public static SdeMaterialImportResult Empty { get; } = new(0, 0);
}
