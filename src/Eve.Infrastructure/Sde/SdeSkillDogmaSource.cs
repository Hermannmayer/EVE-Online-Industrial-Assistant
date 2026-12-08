using System.Globalization;
using Eve.Domain.Skills;
using YamlDotNet.Core;
using YamlDotNet.Core.Events;

namespace Eve.Infrastructure.Sde;

/// <summary>流式读取 SDE <c>fsd/typeDogma.yaml</c>，取出技能条目。</summary>
/// <remarks>
/// <para>
/// **必须流式读**：这份文件 26 MB / 约 150 万行（25,828 个 type 条目、每条约 30 行属性）。
/// 用 <c>YamlStream</c> 整份加载会先建成一棵完整的事件对象图 —— 实测内存峰值超过 1 GB，
/// 而其中 99% 的内容（武器、舰船、无人机的 dogma）本程序根本不看。
/// <see cref="Parser"/> 是拉取式（pull）的：<c>MoveNext</c> 一次只前进一个事件，
/// 内存里只留一条条目的属性表。
/// </para>
/// <para>
/// **只挑技能**：调用方给出「哪些 type_id 是技能」（来自 <c>ref.item</c> 的
/// <c>category_id = 16</c>），不在集合里的条目直接跳过 —— 但仍然要读到它的结尾，
/// 否则事件流会对不齐，把后面的 key 当成 value。
/// </para>
/// <para>
/// **不写数据库**：本类只负责「文件 → 技能数据」。写库归属未定时（ref 库当前没有
/// 技能专用表，见 <see cref="SkillDogmaParser"/> 的说明）先把解析这步落地，
/// 将来表结构定了，导入器只是把这层的输出写进去。
/// </para>
/// </remarks>
public sealed class SdeSkillDogmaSource
{
    /// <summary>typeDogma 的文件名。</summary>
    public const string DogmaFile = "typeDogma.yaml";

    private const string DirFsd = "fsd";
    private const string KeyDogmaAttributes = "dogmaAttributes";
    private const string KeyAttributeId = "attributeID";
    private const string KeyValue = "value";

    private readonly string _root;

    /// <summary>创建读取器。</summary>
    /// <param name="root">解压后的 SDE 根目录。</param>
    public SdeSkillDogmaSource(string root)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(root);
        _root = root;
    }

    /// <summary>文件是否就位。</summary>
    public bool IsAvailable => FindFile() is not null;

    /// <summary>读取指定技能集合的 dogma 数据。</summary>
    /// <param name="skillTypeIds">要取的技能 type_id 集合（<c>ref.item</c> 里 category_id = 16 的那些）。</param>
    /// <param name="progress">进度回调（0–1）；可选。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>技能 type_id → 已解析的技能数据；文件缺失时返回空字典。</returns>
    /// <remarks>
    /// **文件缺失返回空字典而不是抛异常**：与其它 SDE 读取器一致，
    /// 一条数据源缺失不该让整轮 SDE 导入白做。
    /// </remarks>
    public IReadOnlyDictionary<int, SkillDogma> ReadSkills(
        IReadOnlySet<int> skillTypeIds,
        IProgress<double>? progress = null,
        CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(skillTypeIds);

        var result = new Dictionary<int, SkillDogma>();
        if (skillTypeIds.Count == 0)
        {
            return result;
        }

        var path = FindFile();
        if (path is null)
        {
            return result;
        }

        using var reader = new StreamReader(path);
        var parser = new Parser(reader);

        // 文档起点（STREAM-START / DOCUMENT-START）先消费掉，之后才是顶层映射。
        while (parser.MoveNext() && parser.Current is not MappingStart)
        {
            cancellationToken.ThrowIfCancellationRequested();
        }

        var seen = 0;
        var matched = 0;

        // 顶层映射：key 是 type_id，value 是 { dogmaAttributes: [...], dogmaEffects: [...] }。
        //
        // **两段式推进是这里唯一正确的写法**：先读 key，再单独 MoveNext 到 value，
        // 然后按 value 的类型决定「解析」还是「整个跳过」。把这两步混在一个 MoveNext 里
        // 会在遇到非映射 value 时错位一格 —— 之后每个属性名都会被当成顶层 key，
        // 全程不抛异常，只是结果全空。
        while (parser.MoveNext() && parser.Current is not MappingEnd)
        {
            cancellationToken.ThrowIfCancellationRequested();

            // key 不是数字（YAML 里不该出现，但坏了也要能继续）：读完 value 保持对齐。
            if (parser.Current is not Scalar key
                || !int.TryParse(key.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId))
            {
                if (parser.MoveNext())
                {
                    SkipNode(parser);
                }

                continue;
            }

            seen++;

            // 前进到 value。
            if (!parser.MoveNext())
            {
                break;
            }

            if (!skillTypeIds.Contains(typeId))
            {
                // **不在技能集合里也必须把 value 整个跳过**，否则下一轮 MoveNext
                // 会落在 value 内部，把属性名当成顶层 key —— 从此全错且不报错。
                // 这是流式解析最容易写错的一处：整份 26 MB 里 25,256 条都要走这条分支。
                SkipNode(parser);
            }
            else
            {
                var attributes = ReadAttributes(parser);
                result[typeId] = SkillDogmaParser.Parse(typeId, attributes);
                matched++;
            }

            // 25,828 个条目里只有 572 个是技能。按条目数报进度而不是按匹配数 ——
            // 按匹配数报会在跳过的条目上一动不动，看起来像卡死了。
            if (seen % 2000 == 0)
            {
                progress?.Report(Math.Min(1.0, seen / ExpectedEntries));
            }
        }

        progress?.Report(1.0);

        // 扫描过的条目数与匹配数只用于诊断：两者差得离谱时（例如技能集合给错），
        // 日志里能立刻看出来，而不是拿到一个空字典去猜「是不是文件不对」。
        LastScannedEntries = seen;
        LastMatchedSkills = matched;
        return result;
    }

    /// <summary>上一次读取扫描过的条目总数（诊断用）。</summary>
    /// <remarks>
    /// 用属性而不是改返回类型：返回类型一变，所有调用点都要跟着改，
    /// 而这个数字只用于日志与报告。
    /// </remarks>
    public int LastScannedEntries { get; private set; }

    /// <summary>上一次读取匹配到的技能数（诊断用）。</summary>
    public int LastMatchedSkills { get; private set; }

    /// <summary>条目总数（仅用于进度百分比）。</summary>
    /// <remarks>实测 25,828 条（2026-07 快照）。写死这个数只是为了让进度条走得均匀，
    /// 与实际条目数略有偏差不影响正确性。</remarks>
    private const double ExpectedEntries = 25828.0;

    /// <summary>读一个条目的 dogmaAttributes，返回属性 id → 值。</summary>
    /// <param name="parser">已停在 value 起始处（或 key 之后）的解析器。</param>
    /// <returns>属性表；没有 dogmaAttributes 时返回空表。</returns>
    /// <remarks>
    /// 结构：<c>dogmaAttributes: [ { attributeID: 182, value: 3386.0 }, … ]</c>。
    /// 每个元素是一个只有两个键的小映射，**键的顺序不保证**（实测 attributeID 在前，
    /// 但 YAML 映射本身无序），因此必须按名字取，不能按位置读。
    /// </remarks>
    private static Dictionary<int, double> ReadAttributes(IParser parser)
    {
        var attributes = new Dictionary<int, double>();

        if (parser.Current is not MappingStart)
        {
            // 调用方已把 Current 停在 value 上。value 不是映射（理论上不该发生）
            // 时整个跳过，绝不能只前进一格 —— 那样会把 value 内部的第一个标量
            // 当成下一个顶层 key。
            SkipNode(parser);
            return attributes;
        }

        // 逐个读 value 映射里的键值对。
        while (parser.MoveNext() && parser.Current is not MappingEnd)
        {
            if (parser.Current is not Scalar sectionKey)
            {
                SkipNode(parser);
                continue;
            }

            if (!string.Equals(sectionKey.Value, KeyDogmaAttributes, StringComparison.Ordinal))
            {
                // dogmaEffects 等其它小节：整个跳过。
                SkipNode(parser);
                continue;
            }

            if (!parser.MoveNext())
            {
                break;
            }

            if (parser.Current is not SequenceStart)
            {
                SkipNode(parser);
                continue;
            }

            while (parser.MoveNext() && parser.Current is not SequenceEnd)
            {
                if (parser.Current is not MappingStart)
                {
                    SkipNode(parser);
                    continue;
                }

                int? attributeId = null;
                double? value = null;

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

                    if (parser.Current is not Scalar fieldValue)
                    {
                        SkipNode(parser);
                        continue;
                    }

                    if (string.Equals(fieldName, KeyAttributeId, StringComparison.Ordinal))
                    {
                        if (int.TryParse(
                                fieldValue.Value,
                                NumberStyles.Integer,
                                CultureInfo.InvariantCulture,
                                out var parsedId))
                        {
                            attributeId = parsedId;
                        }
                    }
                    else if (string.Equals(fieldName, KeyValue, StringComparison.Ordinal))
                    {
                        if (SkillDogmaParser.TryParseValue(fieldValue.Value, out var parsedValue))
                        {
                            value = parsedValue;
                        }
                    }
                }

                // 两个字段都齐才收：只有 attributeID 没有 value 时写 0
                // 会让「值为 0 的属性」与「缺失的属性」混为一谈。
                if (attributeId is { } id && value is { } v)
                {
                    attributes[id] = v;
                }
            }
        }

        return attributes;
    }

    /// <summary>跳过一个完整的节点。</summary>
    /// <param name="parser">解析器。</param>
    /// <remarks>
    /// 事件流的偏移量靠嵌套深度推进：映射/序列起点 +1、终点 −1，
    /// 回到 0 且是一个「值节点」时结束。标量本身就是一个完整节点，直接返回。
    /// </remarks>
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

    /// <summary>找 typeDogma.yaml：新版在 fsd/ 下，老版在根目录。</summary>
    /// <returns>存在的路径；否则 null。</returns>
    private string? FindFile()
    {
        foreach (var candidate in new[]
        {
            Path.Combine(_root, DirFsd, DogmaFile),
            Path.Combine(_root, DogmaFile),
        })
        {
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }

        return null;
    }
}
