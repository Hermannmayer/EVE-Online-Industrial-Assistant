using System.Globalization;
using Eve.Domain.Sde;
using Eve.Infrastructure.Data;
using YamlDotNet.RepresentationModel;

namespace Eve.Infrastructure.Sde;

/// <summary>把 SDE 的市场分组树导入 ref 库：写 <c>market_tree</c>，并回填 <c>item</c> 的两个市场分组名列。</summary>
/// <remarks>
/// <para>
/// **名字在这里完全可得，而且字段名不叫 <c>name</c> 而叫 <c>nameID</c>**。
/// 这是本模块最重要的一条事实，也是「市场分组名全空」的真正成因：
/// <c>fsd/marketGroups.yaml</c> 每个条目的名字放在 <c>nameID</c> 下（八种语言的映射），
/// 而 <see cref="SdeItemImporter"/> 读分组名时只认 <c>name</c> 键
/// （那个键属于 <c>fsd/groups.yaml</c>，物品的 group_id 才走那条路）。
/// 两个文件长的不是同一张脸 —— 用同一段读取代码去读，市场分组名就会**静默**读成空串：
/// 不抛异常、不报警、物品照样导入，只是名字全是空的，事后很难看出是哪一步漏了。
/// </para>
/// <para>
/// 实测（2026-12 的 SDE，<c>marketGroups.yaml</c> 1.4 MB）：
/// 顶层是 <c>id → 属性</c> 的映射，共 <b>2038</b> 个分组；
/// <c>nameID</c> 出现 2038 次（<b>一个不缺</b>），且 de/en/es/fr/ja/ko/ru/zh 八种语言都有值，
/// 只有 7 个条目额外带 <c>it</c>；
/// <c>parentGroupID</c> 2019 个（19 个是根分类）、<c>iconID</c> 2008 个、<c>descriptionID</c> 1564 个、<c>hasTypes</c> 2038 个。
/// 所以「名字不可得」在本版 SDE 上是不成立的 —— 空名字是代码没读对字段，不是数据没有。
/// </para>
/// <para>
/// **表名是 <c>market_tree</c> 不是 <c>market_group</c>**：ref 库里能写市场分组的只有
/// <c>market_tree(market_group_id, parent_group_id, en_name, zh_name, icon_id)</c> 这一张表
/// （查 <c>sqlite_master</c> 得到，不是照邻表推断的）。名字没有单独的列，
/// 就存在这张表自己的 <c>en_name</c> / <c>zh_name</c> 里。
/// </para>
/// <para>
/// **不建表**：v2 的 <c>src</c> 里没有任何建表语句（schema 随库文件发布），
/// 这里也照办。表不存在时返回 <see cref="SdeMarketGroupImportResult.TableMissing"/> 而不是
/// 抛异常 —— 但也不是悄悄返回 0：调用方必须能区分「没有数据可导」与「库版本太老」。
/// </para>
/// </remarks>
public sealed class SdeMarketGroupImporter
{
    /// <summary>每批写入条数。</summary>
    /// <remarks>与其它导入器同口径：单事务持锁数秒会让并行初始化撞 database is locked。</remarks>
    public const int BatchSize = 500;

    private readonly EveDatabase _database;

    /// <summary>创建导入器。</summary>
    /// <param name="database">连接工厂。**ref 库需要可写**。</param>
    public SdeMarketGroupImporter(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <summary>导入市场分组树，并回填物品的市场分组名。</summary>
    /// <param name="sdeRoot">解压后的 SDE 根目录。</param>
    /// <param name="progress">进度回调（0–1）；可选。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>导入统计。</returns>
    /// <remarks>副作用：写 ref 库的 market_tree 表，并更新 item 表的两个市场分组名列。</remarks>
    public SdeMarketGroupImportResult Import(
        string sdeRoot,
        IProgress<double>? progress = null,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(sdeRoot);

        var path = FindFile(sdeRoot);
        if (path is null)
        {
            return SdeMarketGroupImportResult.Empty;
        }

        var rows = ReadGroups(path, cancellationToken);
        if (rows.Count == 0)
        {
            return SdeMarketGroupImportResult.Empty;
        }

        using var scope = _database.Acquire(DatabaseAlias.Ref);

        // **必须写 ref.sqlite_master，不能写 sqlite_master**：
        // 这条连接的 main 是一张空的 :memory: 库，四个真实库全是 ATTACH 进来的。
        // 裸 sqlite_master 查的是 main，永远查不到 market_tree —— 而且不报错，
        // 只是所有表都被判成「不存在」。
        if (!TableExists(scope, TreeTable))
        {
            return SdeMarketGroupImportResult.Empty with { TableMissing = true };
        }

        WriteTree(scope, rows, progress, cancellationToken);

        // **item 表缺失时跳过回填，而不是让它抛异常**：ref 库版本太老 / 被外部弄坏时，
        // item 表可能不存在。回填那句 UPDATE 会抛 SqliteException，
        // 而调用方（SdeImportService）把异常一律当成「这一步整个失败」——
        // 结果是 market_tree 明明已经写好了 2038 行，却对外报告 0 行。
        // 树写成了、名字没回填，应该如实报告成「树是好的、物品名没补」。
        var itemsWithName = TableExists(scope, ItemTable)
            ? BackfillItemNames(scope, cancellationToken)
            : 0;

        progress?.Report(1.0);

        return new SdeMarketGroupImportResult(
            Groups: rows.Count,
            Named: rows.Count(row => !string.IsNullOrEmpty(row.Name.Pick(EnglishLanguage))),
            Parented: rows.Count(row => row.ParentGroupId is not null),
            ItemsWithName: itemsWithName);
    }

    /// <summary>找 marketGroups.yaml；新版在 fsd/ 下，老版在根目录。</summary>
    /// <param name="root">SDE 根目录。</param>
    /// <returns>找到的路径；都没有时返回 null。</returns>
    /// <remarks>
    /// 两个位置都要试：只认 <c>fsd/</c> 时换成老版 SDE 会「找不到文件 → 导入 0 条」，
    /// 与 <see cref="SdeItemImporter"/> 处理 typeIDs.yaml 的方式保持一致。
    /// </remarks>
    private static string? FindFile(string root)
    {
        foreach (var candidate in new[]
        {
            Path.Combine(root, DirFsd, GroupsFile),
            Path.Combine(root, GroupsFile),
        })
        {
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }

        return null;
    }

    /// <summary>读整份 marketGroups.yaml。</summary>
    /// <param name="path">文件路径。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>分组行；解析失败返回空列表。</returns>
    /// <remarks>
    /// 文件只有 1.4 MB / 2038 条，整份载入 YamlStream 是可接受的 —— 不为了省这点内存
    /// 去写流式解析（YamlDotNet 的 RepresentationModel 也不支持逐节点流式读单文档）。
    /// </remarks>
    private static List<GroupRow> ReadGroups(string path, CancellationToken cancellationToken)
    {
        var rows = new List<GroupRow>();

        using var reader = new StreamReader(path);
        var yaml = new YamlStream();
        yaml.Load(reader);

        if (yaml.Documents.Count == 0 || yaml.Documents[0].RootNode is not YamlMappingNode root)
        {
            return rows;
        }

        foreach (var entry in root.Children)
        {
            cancellationToken.ThrowIfCancellationRequested();

            if (entry.Key is not YamlScalarNode keyNode
                || !int.TryParse(keyNode.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var groupId)
                || entry.Value is not YamlMappingNode body)
            {
                continue;
            }

            rows.Add(new GroupRow(
                MarketGroupId: groupId,
                ParentGroupId: ReadInt(body, KeyParentGroupId),
                IconId: ReadInt(body, KeyIconId),
                Name: ReadLocalizedName(body)));
        }

        return rows;
    }

    /// <summary>读本地化名：**先找 nameID，再兜底找 name，整份语言映射都读出来**。</summary>
    /// <param name="body">该条目的属性映射。</param>
    /// <returns>语言代码 → 文本。</returns>
    /// <remarks>
    /// <para>
    /// **两个键都试**：本版 SDE 的 marketGroups.yaml 用 <c>nameID</c>，
    /// 而 groups.yaml 用 <c>name</c>；早期 SDE 版本里 marketGroups 也用过 <c>name</c>。
    /// 只认一个键，换 SDE 版本时就会静默读出空名字（正是「市场分组名全空」的现状）。
    /// </para>
    /// <para>
    /// 与 <see cref="SdeItemImporter"/> 一致，不写死语言：整份映射读成字典，
    /// 挑选交给 <see cref="SdeLocalizedName.Pick"/>（i18n 要求，计划 §6.1）。
    /// 另兼容「纯字符串」形态（老版 SDE 没有语言信息，记成 <c>und</c>）。
    /// </para>
    /// </remarks>
    private static SdeLocalizedName ReadLocalizedName(YamlMappingNode body)
    {
        if (!TryGetChild(body, KeyNameId, out var node) && !TryGetChild(body, KeyName, out node))
        {
            return SdeLocalizedName.Empty;
        }

        if (node is YamlScalarNode scalar)
        {
            return new SdeLocalizedName(
                new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
                {
                    [UnknownLanguage] = scalar.Value ?? string.Empty,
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

    /// <summary>整表重建 market_tree。</summary>
    /// <param name="scope">可写的 ref 作用域。</param>
    /// <param name="rows">要写入的分组。</param>
    /// <param name="progress">进度回调。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <remarks>
    /// <para>
    /// **先删后插，而不是只做 INSERT OR REPLACE**：market_tree 是 SDE 派生出来的树，
    /// 只覆盖新行会把新版 SDE 里已经删掉的分组留在表里 ——
    /// 实测现有库就有 56 个这样的幽灵 id（3754、3755… 在 2026-12 的 SDE 里已不存在），
    /// 留着会让分类下拉出现一个点进去没有任何物品的分类。与 <see cref="SdeMapImporter"/> 同口径。
    /// </para>
    /// <para>
    /// DELETE 放在**第一批插入的事务里**而不是单独提交：中途失败时整批回滚，
    /// 不会留下「表已清空、数据还没进来」的中间态（那比留着旧数据糟得多）。
    /// </para>
    /// </remarks>
    private static void WriteTree(
        EveConnectionScope scope,
        IReadOnlyList<GroupRow> rows,
        IProgress<double>? progress,
        CancellationToken cancellationToken)
    {
        for (var offset = 0; offset < rows.Count; offset += BatchSize)
        {
            cancellationToken.ThrowIfCancellationRequested();

            using var transaction = scope.Connection.BeginTransaction();

            if (offset == 0)
            {
                using var clear = scope.CreateCommand(DeleteSql);
                clear.Transaction = transaction;
                clear.ExecuteNonQuery();
            }

            var end = Math.Min(offset + BatchSize, rows.Count);

            for (var i = offset; i < end; i++)
            {
                var row = rows[i];

                using var command = scope.CreateCommand(InsertSql);
                command.Transaction = transaction;
                command.Parameters.AddWithValue(ParamId, row.MarketGroupId);
                command.Parameters.AddWithValue(ParamParent, (object?)row.ParentGroupId ?? DBNull.Value);
                // 表结构写死了 en/zh 两列（历史遗留，用户要求不动表结构），
                // 取值走 SdeLocalizedName.Pick —— 语言逻辑集中在一处，新增语言只改那里。
                command.Parameters.AddWithValue(ParamEn, row.Name.Pick(EnglishLanguage));
                command.Parameters.AddWithValue(ParamZh, row.Name.Pick(ChineseLanguage));
                // **图标缺失写 NULL，不写 0**：现有数据里 0 是一个真实取值
                // （「特别版用品」那一行就是 0），拿 0 冒充缺失会让两者再也分不开。
                command.Parameters.AddWithValue(ParamIcon, (object?)row.IconId ?? DBNull.Value);
                command.ExecuteNonQuery();
            }

            transaction.Commit();
            progress?.Report((double)end / rows.Count * 0.9);
        }
    }

    /// <summary>把市场分组名回填到 item 表的两个市场分组名列。</summary>
    /// <param name="scope">可写的 ref 作用域。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>回填后有名字的物品行数。</returns>
    /// <remarks>
    /// <para>
    /// **名字从 market_tree 里取，而不是把解析出来的字典再写一遍**：
    /// 同一份名字存两处，迟早会一处更新一处漏 —— 显示成「分类下拉叫 A、物品列表叫 B」，
    /// 这种不一致最难解释。这里让 market_tree 当唯一来源，item 只是跟着它更新。
    /// </para>
    /// <para>
    /// 用一条相关子查询 UPDATE 而不是逐行写：5 万行物品逐行进事务要几秒，
    /// 而 market_tree 的主键正好是 market_group_id，子查询是主键查找。
    /// 取不到名字的写空串（不是 NULL）—— 与既有数据的口径一致（原来是 ''）。
    /// </para>
    /// </remarks>
    private static int BackfillItemNames(EveConnectionScope scope, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();

        using (var transaction = scope.Connection.BeginTransaction())
        {
            using var update = scope.CreateCommand(UpdateItemSql);
            update.Transaction = transaction;
            update.ExecuteNonQuery();
            transaction.Commit();
        }

        using var count = scope.CreateCommand(CountItemNamesSql);
        return Convert.ToInt32(count.ExecuteScalar(), CultureInfo.InvariantCulture);
    }

    /// <summary>指定表是否存在于 ref 库。</summary>
    /// <param name="scope">ref 作用域。</param>
    /// <param name="table">表名。</param>
    /// <returns>存在返回 true。</returns>
    /// <remarks>
    /// <c>ref.sqlite_master</c> 而不是 <c>sqlite_master</c>：见调用点的说明。
    /// 表名走参数绑定而不是拼 SQL —— 名称是常量，但拼字符串的习惯一旦养成就迟早出事。
    /// </remarks>
    private static bool TableExists(EveConnectionScope scope, string table)
    {
        using var command = scope.CreateCommand(TableExistsSql);
        command.Parameters.AddWithValue(ParamTable, table);
        return command.ExecuteScalar() is not null;
    }

    private static bool TryGetChild(YamlMappingNode body, string key, out YamlNode node)
    {
        if (body.Children.TryGetValue(new YamlScalarNode(key), out var found))
        {
            node = found;
            return true;
        }

        node = null!;
        return false;
    }

    private static int? ReadInt(YamlMappingNode body, string key)
    {
        if (!TryGetChild(body, key, out var node)
            || node is not YamlScalarNode scalar
            || scalar.Value is not { } text)
        {
            return null;
        }

        return int.TryParse(text, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value)
            ? value
            : null;
    }

    private const string DirFsd = "fsd";
    private const string GroupsFile = "marketGroups.yaml";
    private const string KeyNameId = "nameID";
    private const string KeyName = "name";
    private const string KeyParentGroupId = "parentGroupID";
    private const string KeyIconId = "iconID";

    /// <summary>老版 SDE 的纯字符串名字没有语言信息，按 ISO 639-2 的「未定」记。</summary>
    private const string UnknownLanguage = "und";

    // 与 SdeItemImporter 同口径：表结构里写死了 en / zh 两列，这里只负责把固定两列填出来；
    // 真正的语言选择仍集中在 SdeLocalizedName.Pick 一处。
    private const string EnglishLanguage = "en";
    private const string ChineseLanguage = "zh";

    private const string ParamId = "$id";
    private const string ParamParent = "$parent";
    private const string ParamEn = "$en";
    private const string ParamZh = "$zh";
    private const string ParamIcon = "$icon";

    /// <summary>市场分组树表名（查 sqlite_master 得到，不是照邻表推断的：ref 库里没有 market_group 表）。</summary>
    private const string TreeTable = "market_tree";

    /// <summary>物品表名；回填市场分组名要写它。</summary>
    private const string ItemTable = "item";

    private const string ParamTable = "$table";

    private const string TableExistsSql =
        "SELECT 1 FROM ref.sqlite_master WHERE type = 'table' AND name = $table";

    private const string DeleteSql = "DELETE FROM ref.market_tree";

    private const string InsertSql =
        "INSERT OR REPLACE INTO ref.market_tree " +
        "(market_group_id, parent_group_id, en_name, zh_name, icon_id) " +
        "VALUES ($id, $parent, $en, $zh, $icon)";

    private const string UpdateItemSql =
        "UPDATE ref.item SET " +
        " en_market_group_name = COALESCE((SELECT m.en_name FROM ref.market_tree m " +
        "   WHERE m.market_group_id = ref.item.market_group_id), ''), " +
        " zh_market_group_name = COALESCE((SELECT m.zh_name FROM ref.market_tree m " +
        "   WHERE m.market_group_id = ref.item.market_group_id), '')";

    private const string CountItemNamesSql =
        "SELECT COUNT(*) FROM ref.item " +
        "WHERE market_group_id IS NOT NULL AND en_market_group_name IS NOT NULL " +
        "  AND en_market_group_name <> ''";

    /// <summary>一行市场分组。</summary>
    /// <param name="MarketGroupId">分组 id。</param>
    /// <param name="ParentGroupId">父分组 id；根分类为 null。</param>
    /// <param name="IconId">图标 id；SDE 没给时为 null。</param>
    /// <param name="Name">本地化名。</param>
    private readonly record struct GroupRow(
        int MarketGroupId,
        int? ParentGroupId,
        int? IconId,
        SdeLocalizedName Name);
}

/// <summary>市场分组导入的统计。</summary>
/// <param name="Groups">写入 market_tree 的分组数。</param>
/// <param name="Named">其中有名字的分组数。</param>
/// <param name="Parented">其中带父分组的分组数（其余是根分类）。</param>
/// <param name="ItemsWithName">回填后有市场分组名的物品行数。</param>
/// <remarks>
/// 这几个数分开报是刻意的：<c>Groups</c> 不为 0 而 <c>Named</c> 为 0，
/// 正说明「行进去了但名字没读到」—— 只看总行数会把这种半成功当成成功。
/// </remarks>
public sealed record SdeMarketGroupImportResult(
    int Groups,
    int Named,
    int Parented,
    int ItemsWithName)
{
    /// <summary>没有导入任何数据。</summary>
    public static SdeMarketGroupImportResult Empty { get; } = new(0, 0, 0, 0);

    /// <summary>ref 库缺少 market_tree 表，一行都没写。</summary>
    /// <remarks>
    /// 与「文件缺失返回 0 行」分开表达：库版本太老和 SDE 没有数据是两回事，
    /// 混成一个 0 会让用户以为导入成功了。
    /// </remarks>
    public bool TableMissing { get; init; }
}
