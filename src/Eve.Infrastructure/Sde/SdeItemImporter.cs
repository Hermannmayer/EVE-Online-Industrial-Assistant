using System.Globalization;
using Eve.Domain.Sde;
using Eve.Infrastructure.Data;
using YamlDotNet.RepresentationModel;

namespace Eve.Infrastructure.Sde;

/// <summary>把一个 SDE 的物品导入器：读 typeIDs.yaml 写 ref.item。</summary>
/// <remarks>
/// <para>
/// **每批提交，不攒到最后**（照抄 v1 的理由）：单事务持有写锁数秒会让并行初始化的
/// 其它步骤撞锁报 <c>database is locked</c>。500 条一批把持锁时间降到百毫秒级。
/// </para>
/// <para>
/// **用 <c>INSERT OR REPLACE</c> 而不是先清表**：SDE 是权威数据，但用户可能
/// 手工补过名字；先清表会在中途失败时留下一个空表，比「留着旧数据」糟得多。
/// </para>
/// </remarks>
public sealed class SdeItemImporter
{
    /// <summary>低于此值的 type_id 不是物品（v1 同口径）。</summary>
    public const int StartTypeId = 17;

    /// <summary>每批写入条数。</summary>
    public const int BatchSize = 500;

    private readonly EveDatabase _database;

    /// <summary>创建导入器。</summary>
    /// <param name="database">连接工厂。**ref 库需要可写**。</param>
    public SdeItemImporter(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <summary>从解压目录导入物品。</summary>
    /// <param name="sdeRoot">解压后的 SDE 根目录。</param>
    /// <param name="progress">进度回调（0–1）；可选。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>实际写入的条数。</returns>
    /// <remarks>副作用：写 ref 库的 item 表。</remarks>
    public int Import(string sdeRoot, IProgress<double>? progress = null, CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(sdeRoot);

        var groups = ReadGroupNames(sdeRoot, "groupIDs.yaml");
        var marketGroups = ReadGroupNames(sdeRoot, "marketGroups.yaml");
        var items = ReadItems(sdeRoot, groups, marketGroups, cancellationToken);

        if (items.Count == 0)
        {
            return 0;
        }

        using var scope = _database.Acquire(DatabaseAlias.Ref);

        for (var offset = 0; offset < items.Count; offset += BatchSize)
        {
            cancellationToken.ThrowIfCancellationRequested();

            using var transaction = scope.Connection.BeginTransaction();
            var end = Math.Min(offset + BatchSize, items.Count);

            for (var i = offset; i < end; i++)
            {
                var item = items[i];

                using var command = scope.CreateCommand(
                    "INSERT OR REPLACE INTO ref.item" +
                    " (type_id, en_name, zh_name, group_id, en_group_name, zh_group_name," +
                    "  market_group_id, en_market_group_name, zh_market_group_name, volume)" +
                    " VALUES ($id, $en, $zh, $gid, $gen, $gzh, $mgid, $mgen, $mgzh, $vol)");

                command.Transaction = transaction;
                command.Parameters.AddWithValue("$id", item.TypeId);
                command.Parameters.AddWithValue("$en", item.EnName);
                command.Parameters.AddWithValue("$zh", item.ZhName);
                command.Parameters.AddWithValue("$gid", (object?)item.GroupId ?? DBNull.Value);
                command.Parameters.AddWithValue("$gen", item.EnGroup);
                command.Parameters.AddWithValue("$gzh", item.ZhGroup);
                command.Parameters.AddWithValue("$mgid", (object?)item.MarketGroupId ?? DBNull.Value);
                command.Parameters.AddWithValue("$mgen", item.EnMarketGroup);
                command.Parameters.AddWithValue("$mgzh", item.ZhMarketGroup);
                command.Parameters.AddWithValue("$vol", item.Volume);

                command.ExecuteNonQuery();
            }

            transaction.Commit();
            progress?.Report((double)end / items.Count);
        }

        return items.Count;
    }

    /// <summary>读一张 groupIDs / marketGroups 文件，得到 id → (英文名, 中文名)。</summary>
    private static Dictionary<int, (string En, string Zh)> ReadGroupNames(string root, string fileName)
    {
        var result = new Dictionary<int, (string, string)>();
        var path = FindFile(root, fileName);
        if (path is null)
        {
            // 找不到不致命：物品仍能导入，只是分组名留空。
            return result;
        }

        using var reader = new StreamReader(path);
        var yaml = new YamlStream();
        yaml.Load(reader);

        if (yaml.Documents.Count == 0 || yaml.Documents[0].RootNode is not YamlMappingNode rootNode)
        {
            return result;
        }

        foreach (var entry in rootNode.Children)
        {
            if (entry.Key is not YamlScalarNode keyNode
                || !int.TryParse(keyNode.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var groupId)
                || entry.Value is not YamlMappingNode body)
            {
                continue;
            }

            var (en, zh) = ReadLocalizedName(body);
            result[groupId] = (en, zh);
        }

        return result;
    }

    /// <summary>读物品列表。</summary>
    private static List<SdeItemRow> ReadItems(
        string root,
        Dictionary<int, (string En, string Zh)> groups,
        Dictionary<int, (string En, string Zh)> marketGroups,
        CancellationToken cancellationToken)
    {
        var items = new List<SdeItemRow>();
        var path = FindFile(root, "typeIDs.yaml") ?? FindFile(root, "types.yaml");

        if (path is null)
        {
            return items;
        }

        using var reader = new StreamReader(path);
        var yaml = new YamlStream();
        yaml.Load(reader);

        if (yaml.Documents.Count == 0 || yaml.Documents[0].RootNode is not YamlMappingNode rootNode)
        {
            return items;
        }

        foreach (var entry in rootNode.Children)
        {
            cancellationToken.ThrowIfCancellationRequested();

            if (entry.Key is not YamlScalarNode keyNode
                || !int.TryParse(keyNode.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId)
                || typeId < StartTypeId
                || entry.Value is not YamlMappingNode body)
            {
                continue;
            }

            var (en, zh) = ReadLocalizedName(body);
            var groupId = ReadInt(body, "groupID");
            var marketGroupId = ReadInt(body, "marketGroupID");

            var (enGroup, zhGroup) = groupId is { } gid && groups.TryGetValue(gid, out var group)
                ? group
                : (string.Empty, string.Empty);

            var (enMarket, zhMarket) = marketGroupId is { } mgid && marketGroups.TryGetValue(mgid, out var mg)
                ? mg
                : (string.Empty, string.Empty);

            items.Add(new SdeItemRow(
                typeId, en, zh, groupId, enGroup, zhGroup, marketGroupId, enMarket, zhMarket,
                ReadDouble(body, "volume") ?? 0.0));
        }

        return items;
    }

    /// <summary>找文件；新版在 fsd/ 下，老版在根目录。</summary>
    private static string? FindFile(string root, string fileName)
    {
        foreach (var candidate in new[]
        {
            Path.Combine(root, "fsd", fileName),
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

    /// <summary>读本地化名；**name 可能是纯字符串也可能是 {en, zh} 映射**。</summary>
    private static (string En, string Zh) ReadLocalizedName(YamlMappingNode body)
    {
        if (!body.Children.TryGetValue(new YamlScalarNode("name"), out var node))
        {
            return (string.Empty, string.Empty);
        }

        if (node is YamlScalarNode scalar)
        {
            return (scalar.Value ?? string.Empty, string.Empty);
        }

        if (node is not YamlMappingNode mapping)
        {
            return (string.Empty, string.Empty);
        }

        return (GetScalar(mapping, "en"), GetScalar(mapping, "zh"));
    }

    private static string GetScalar(YamlMappingNode node, string key)
        => node.Children.TryGetValue(new YamlScalarNode(key), out var value)
            && value is YamlScalarNode scalar
            && scalar.Value is { } text
            ? text
            : string.Empty;

    private static int? ReadInt(YamlMappingNode body, string key)
    {
        var text = GetScalarOrNull(body, key);
        return int.TryParse(text, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value)
            ? value
            : null;
    }

    private static double? ReadDouble(YamlMappingNode body, string key)
    {
        var text = GetScalarOrNull(body, key);
        return double.TryParse(text, NumberStyles.Float, CultureInfo.InvariantCulture, out var value)
            ? value
            : null;
    }

    private static string? GetScalarOrNull(YamlMappingNode body, string key)
        => body.Children.TryGetValue(new YamlScalarNode(key), out var node)
            && node is YamlScalarNode scalar
            ? scalar.Value
            : null;

    /// <summary>待写入的一行物品。</summary>
    private readonly record struct SdeItemRow(
        int TypeId,
        string EnName,
        string ZhName,
        int? GroupId,
        string EnGroup,
        string ZhGroup,
        int? MarketGroupId,
        string EnMarketGroup,
        string ZhMarketGroup,
        double Volume);
}
