using System.Globalization;
using Eve.Domain.Sde;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;
using YamlDotNet.Core;
using YamlDotNet.Core.Events;

namespace Eve.Infrastructure.Sde;

/// <summary>把一个 SDE 的物品导入器：读 typeIDs.yaml / types.yaml 写 ref.item。</summary>
public sealed class SdeItemImporter
{
    /// <summary>低于此值的 type_id 不是物品（v1 同口径）。</summary>
    public const int StartTypeId = 17;

    /// <summary>每批写入条数。</summary>
    public const int BatchSize = 2000;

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

        var groups = ReadGroupNames(sdeRoot, "groups.yaml", "groupIDs.yaml");
        var marketGroups = ReadGroupNames(sdeRoot, "marketGroups.yaml");
        var items = ReadItems(sdeRoot, groups, marketGroups, cancellationToken);

        if (items.Count == 0)
        {
            return 0;
        }

        using var scope = _database.Acquire(DatabaseAlias.Ref);
        ExecutePragma(scope, "PRAGMA synchronous = NORMAL; PRAGMA temp_store = MEMORY;");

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

        var pId = command.Parameters.Add("$id", SqliteType.Integer);
        var pEn = command.Parameters.Add("$en", SqliteType.Text);
        var pZh = command.Parameters.Add("$zh", SqliteType.Text);
        var pGid = command.Parameters.Add("$gid", SqliteType.Integer);
        var pGen = command.Parameters.Add("$gen", SqliteType.Text);
        var pGzh = command.Parameters.Add("$gzh", SqliteType.Text);
        var pMgid = command.Parameters.Add("$mgid", SqliteType.Integer);
        var pMgen = command.Parameters.Add("$mgen", SqliteType.Text);
        var pMgzh = command.Parameters.Add("$mgzh", SqliteType.Text);
        var pVol = command.Parameters.Add("$vol", SqliteType.Real);
        command.Prepare();

        for (var offset = 0; offset < items.Count; offset += BatchSize)
        {
            cancellationToken.ThrowIfCancellationRequested();

            using var transaction = scope.Connection.BeginTransaction();
            command.Transaction = transaction;
            var end = Math.Min(offset + BatchSize, items.Count);

            for (var i = offset; i < end; i++)
            {
                var item = items[i];
                pId.Value = item.TypeId;
                pEn.Value = Column(item.Name, "en");
                pZh.Value = Column(item.Name, "zh");
                pGid.Value = (object?)item.GroupId ?? DBNull.Value;
                pGen.Value = Column(item.Group, "en");
                pGzh.Value = Column(item.Group, "zh");
                pMgid.Value = (object?)item.MarketGroupId ?? DBNull.Value;
                pMgen.Value = Column(item.MarketGroup, "en");
                pMgzh.Value = Column(item.MarketGroup, "zh");
                pVol.Value = item.Volume;
                command.ExecuteNonQuery();
            }

            transaction.Commit();
            progress?.Report((double)end / items.Count);
        }

        return items.Count;
    }

    /// <summary>流式读取分组文件，得到 id → 本地化名。</summary>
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
        var parser = new Parser(reader);

        if (!MoveToRootMapping(parser, CancellationToken.None))
        {
            return result;
        }

        while (parser.MoveNext() && parser.Current is not MappingEnd)
        {
            if (parser.Current is not Scalar keyScalar
                || !int.TryParse(keyScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var groupId))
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

            var name = SdeLocalizedName.Empty;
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

                if (string.Equals(propName, "name", StringComparison.Ordinal)
                    || string.Equals(propName, "nameID", StringComparison.Ordinal))
                {
                    name = ReadLocalizedName(parser);
                }
                else
                {
                    SkipNode(parser);
                }
            }

            result[groupId] = name;
        }

        return result;
    }

    /// <summary>流式读取物品列表。</summary>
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
        var parser = new Parser(reader);

        if (!MoveToRootMapping(parser, cancellationToken))
        {
            return items;
        }

        while (parser.MoveNext() && parser.Current is not MappingEnd)
        {
            cancellationToken.ThrowIfCancellationRequested();

            if (parser.Current is not Scalar keyScalar
                || !int.TryParse(keyScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId))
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

            if (typeId < StartTypeId || parser.Current is not MappingStart)
            {
                SkipNode(parser);
                continue;
            }

            var name = SdeLocalizedName.Empty;
            int? groupId = null;
            int? marketGroupId = null;
            double volume = 0.0;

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

                switch (propName)
                {
                    case "name":
                    case "nameID":
                        name = ReadLocalizedName(parser);
                        break;

                    case "groupID":
                        if (parser.Current is Scalar gidScalar
                            && int.TryParse(gidScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsedGid))
                        {
                            groupId = parsedGid;
                        }
                        else
                        {
                            SkipNode(parser);
                        }

                        break;

                    case "marketGroupID":
                        if (parser.Current is Scalar mgidScalar
                            && int.TryParse(mgidScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsedMgid))
                        {
                            marketGroupId = parsedMgid;
                        }
                        else
                        {
                            SkipNode(parser);
                        }

                        break;

                    case "volume":
                        if (parser.Current is Scalar volScalar
                            && double.TryParse(volScalar.Value, NumberStyles.Float, CultureInfo.InvariantCulture, out var parsedVol))
                        {
                            volume = parsedVol;
                        }
                        else
                        {
                            SkipNode(parser);
                        }

                        break;

                    default:
                        SkipNode(parser);
                        break;
                }
            }

            var group = groupId is { } gid && groups.TryGetValue(gid, out var found)
                ? found
                : SdeLocalizedName.Empty;

            var marketGroup = marketGroupId is { } mgid && marketGroups.TryGetValue(mgid, out var foundMarket)
                ? foundMarket
                : SdeLocalizedName.Empty;

            items.Add(new SdeItemRow(typeId, name, groupId, group, marketGroupId, marketGroup, volume));
        }

        return items;
    }

    private static bool MoveToRootMapping(IParser parser, CancellationToken cancellationToken)
    {
        while (parser.MoveNext())
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (parser.Current is MappingStart)
            {
                return true;
            }
        }

        return false;
    }

    private static SdeLocalizedName ReadLocalizedName(IParser parser)
    {
        if (parser.Current is Scalar scalar)
        {
            return new SdeLocalizedName(
                new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
                {
                    ["und"] = scalar.Value ?? string.Empty,
                });
        }

        if (parser.Current is not MappingStart)
        {
            SkipNode(parser);
            return SdeLocalizedName.Empty;
        }

        var byLanguage = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        while (parser.MoveNext() && parser.Current is not MappingEnd)
        {
            if (parser.Current is not Scalar langKey)
            {
                SkipNode(parser);
                continue;
            }

            var lang = langKey.Value;
            if (!parser.MoveNext())
            {
                break;
            }

            if (parser.Current is Scalar textScalar)
            {
                if (!string.IsNullOrWhiteSpace(lang))
                {
                    byLanguage[lang] = textScalar.Value ?? string.Empty;
                }
            }
            else
            {
                SkipNode(parser);
            }
        }

        return new SdeLocalizedName(byLanguage);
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

    private static void ExecutePragma(EveConnectionScope scope, string sql)
    {
        using var command = scope.CreateCommand(sql);
        command.ExecuteNonQuery();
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

    private static string Column(SdeLocalizedName name, string language)
        => name.Languages.Contains(language, StringComparer.OrdinalIgnoreCase)
            ? name.Pick(language)
            : string.Empty;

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
