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

        // **文件名在不同 SDE 版本间变过**：新源是 groups.yaml，老源是 groupIDs.yaml。
        // 只认一个名字会静默返回空字典 —— 物品照样导入，但分组名全空且不报错。
        // （这正是本次踩到的坑：v1 的代码里写的是 groupIDs.yaml，照抄会漏。）
        var groups = ReadGroupNames(sdeRoot, "groups.yaml", "groupIDs.yaml");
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

                // **不能用 INSERT OR REPLACE 直接覆盖名字列**。
                //
                // 实测本版 SDE：有些物品在 types.yaml 里**只有 en、没有 zh**
                //（例：87136 只有 "Incomplete Warden Projections"）。
                // 而库里那一行可能带着历史中文名（「不完整的残缺典狱长投影」）。
                // OR REPLACE 会把整行换掉，中文名被空串覆盖 —— **不可逆**，
                // 再导一次也变不回来，因为源头就没有中文。
                //
                // 改法：新值是空串时保留旧值。COALESCE/NULLIF 组合表达的正是
                // 「SDE 给了就用 SDE 的，SDE 没给就留着库里原有的」。
                using var command = scope.CreateCommand(
                    "INSERT INTO ref.item" +
                    " (type_id, en_name, zh_name, group_id, en_group_name, zh_group_name," +
                    "  market_group_id, en_market_group_name, zh_market_group_name, volume)" +
                    " VALUES ($id, $en, $zh, $gid, $gen, $gzh, $mgid, $mgen, $mgzh, $vol)" +
                    " ON CONFLICT(type_id) DO UPDATE SET" +
                    "  en_name = COALESCE(NULLIF(excluded.en_name, ''), ref.item.en_name)," +
                    "  zh_name = COALESCE(NULLIF(excluded.zh_name, ''), ref.item.zh_name)," +
                    "  group_id = excluded.group_id," +
                    "  en_group_name = COALESCE(NULLIF(excluded.en_group_name, ''), ref.item.en_group_name)," +
                    "  zh_group_name = COALESCE(NULLIF(excluded.zh_group_name, ''), ref.item.zh_group_name)," +
                    "  market_group_id = excluded.market_group_id," +
                    "  en_market_group_name = COALESCE(NULLIF(excluded.en_market_group_name, ''), ref.item.en_market_group_name)," +
                    "  zh_market_group_name = COALESCE(NULLIF(excluded.zh_market_group_name, ''), ref.item.zh_market_group_name)," +
                    "  volume = excluded.volume");

                command.Transaction = transaction;
                command.Parameters.AddWithValue("$id", item.TypeId);
                // 表结构写死了 en/zh 两列（历史遗留，用户要求不动表结构），
                // 但取值走 SdeLocalizedName.Pick —— 语言逻辑集中在一处，新增语言只改那里。
                command.Parameters.AddWithValue("$en", Column(item.Name, "en"));
                command.Parameters.AddWithValue("$zh", Column(item.Name, "zh"));
                command.Parameters.AddWithValue("$gid", (object?)item.GroupId ?? DBNull.Value);
                command.Parameters.AddWithValue("$gen", Column(item.Group, "en"));
                command.Parameters.AddWithValue("$gzh", Column(item.Group, "zh"));
                command.Parameters.AddWithValue("$mgid", (object?)item.MarketGroupId ?? DBNull.Value);
                command.Parameters.AddWithValue("$mgen", Column(item.MarketGroup, "en"));
                command.Parameters.AddWithValue("$mgzh", Column(item.MarketGroup, "zh"));
                command.Parameters.AddWithValue("$vol", item.Volume);

                command.ExecuteNonQuery();
            }

            transaction.Commit();
            progress?.Report((double)end / items.Count);
        }

        return items.Count;
    }

    /// <summary>读一张分组文件，得到 id → 本地化名。</summary>
    /// <param name="root">SDE 根目录。</param>
    /// <param name="fileNames">候选文件名，按顺序试第一个存在的。</param>
    /// <returns>分组 id 到本地化名的映射。</returns>
    /// <remarks>找不到不致命：物品仍能导入，只是分组名留空。</remarks>
    private static Dictionary<int, SdeLocalizedName> ReadGroupNames(string root, params string[] fileNames)
    {
        var result = new Dictionary<int, SdeLocalizedName>();

        string? path = null;
        foreach (var fileName in fileNames)
        {
            path = FindFile(root, fileName);
            if (path is not null)
            {
                break;
            }
        }

        if (path is null)
        {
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

            result[groupId] = ReadLocalizedName(body);
        }

        return result;
    }

    /// <summary>读物品列表。</summary>
    private static List<SdeItemRow> ReadItems(
        string root,
        Dictionary<int, SdeLocalizedName> groups,
        Dictionary<int, SdeLocalizedName> marketGroups,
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

            var name = ReadLocalizedName(body);
            var groupId = ReadInt(body, "groupID");
            var marketGroupId = ReadInt(body, "marketGroupID");

            // 分组名缺失时给空名称而不是 null：SdeItemRow 的字段是不可空类型，
            // 而 SdeLocalizedName.Empty 在 Pick 时会自然返回空串。
            var group = groupId is { } gid && groups.TryGetValue(gid, out var found)
                ? found
                : SdeLocalizedName.Empty;

            var marketGroup = marketGroupId is { } mgid && marketGroups.TryGetValue(mgid, out var foundMarket)
                ? foundMarket
                : SdeLocalizedName.Empty;

            items.Add(new SdeItemRow(
                typeId, name, groupId, group, marketGroupId, marketGroup,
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

    /// <summary>读本地化名：**整份语言映射读出来，不写死任何语言代码**。</summary>
    /// <param name="body">该条目的属性映射。</param>
    /// <returns>语言 → 文本。</returns>
    /// <remarks>
    /// <para>
    /// **这是 i18n 要求的落地点**（计划 §6.1）：SDE 的 <c>name</c> 实际有
    /// de/en/es/fr/ja/ko/ru/zh 八种语言，原先只取 en/zh 两个键 ——
    /// 换语言时会静默给出空值，而空值不会报错，只会显示成空白。
    /// </para>
    /// <para>
    /// 兼容三种形态：纯字符串（老版 SDE）、语言映射、其他（返回空）。
    /// </para>
    /// </remarks>
    private static SdeLocalizedName ReadLocalizedName(YamlMappingNode body)
    {
        // **两个键都要试：name 与 nameID。这是「市场分组名全空」的真正成因。**
        //
        // groups.yaml（物品分组）用 `name`，而 marketGroups.yaml（市场分组）用 `nameID` ——
        // 两个文件的字段名不一样，用同一段只看 `name` 的代码去读，
        // 市场分组名会**静默**读成空串：不抛异常、不报警、导入照样「成功」，
        // 事后只能靠「物品的市场分组名为什么全是空的」这种问题反向追查。
        //
        // 实测 2026-12 的 SDE：marketGroups.yaml 2038 个条目，
        // nameID 出现 2038 次且八种语言齐全，name 出现 0 次。
        // 只认 name 就是 100% 读不到，而不是「偶尔缺几条」。
        if (!body.Children.TryGetValue(new YamlScalarNode("name"), out var node)
            && !body.Children.TryGetValue(new YamlScalarNode("nameID"), out node))
        {
            return SdeLocalizedName.Empty;
        }

        if (node is YamlScalarNode scalar)
        {
            // 老版 SDE 的 name 是纯字符串，没有语言信息。
            // 记成 "und"（ISO 639-2 的「未定」）而不是猜一种语言。
            return new SdeLocalizedName(
                new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
                {
                    ["und"] = scalar.Value ?? string.Empty,
                });
        }

        if (node is not YamlMappingNode mapping)
        {
            return SdeLocalizedName.Empty;
        }

        var byLanguage = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var entry in mapping.Children)
        {
            if (entry.Key is YamlScalarNode language
                && entry.Value is YamlScalarNode text
                && !string.IsNullOrWhiteSpace(language.Value))
            {
                byLanguage[language.Value] = text.Value ?? string.Empty;
            }
        }

        return new SdeLocalizedName(byLanguage);
    }

    /// <summary>取某个语言的文本；**仅用于写既有表结构**（en_name / zh_name 两列是历史遗留）。</summary>
    /// <param name="name">本地化名。</param>
    /// <param name="language">语言代码。</param>
    /// <returns>该语言文本；没有时返回空串。</returns>
    /// <remarks>
    /// 表结构动不了（用户要求数据不错乱），所以这里仍要挑出 en/zh 两列的内容。
    /// **但挑选逻辑集中在 Pick 里**，将来加语言只改那一个地方。
    /// </remarks>
    private static string Column(SdeLocalizedName name, string language)
    {
        // **不能直接用 Pick**：Pick 在没有该语言时会回退到别的语言
        //（这是展示层的正确行为，但对落盘是错的）。
        //
        // 实测：87136 在 types.yaml 里只有 en。用 Pick("zh") 会返回英文，
        // 于是「写中文列」这个动作把英文写进了 zh_name，覆盖掉库里的历史中文名。
        // 我原先以为 Pick 会返回空串，于是写了 NULLIF(...,'') 兜底 —— 那个兜底
        // 永远不会触发，因为 Pick 几乎总能回退到某个语言。
        //
        // 落盘要的是「这个语言确实存在吗」：不存在就写空串，
        // 由 SQL 层的 COALESCE 保留库里原有的值。
        return name.Languages.Contains(language, StringComparer.OrdinalIgnoreCase)
            ? name.Pick(language)
            : string.Empty;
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
        SdeLocalizedName Name,
        int? GroupId,
        SdeLocalizedName Group,
        int? MarketGroupId,
        SdeLocalizedName MarketGroup,
        double Volume);
}
