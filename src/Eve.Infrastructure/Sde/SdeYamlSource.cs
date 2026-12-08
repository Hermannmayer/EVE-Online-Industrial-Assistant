using System.Globalization;
using Eve.Domain.Sde;
using YamlDotNet.RepresentationModel;

namespace Eve.Infrastructure.Sde;

/// <summary>从解压后的 SDE 目录读 YAML。</summary>
/// <remarks>
/// <para>
/// **文件名叫 <c>typeIDs.yaml</c>**（不是 types.yaml）：顶层映射 typeId → 属性。
/// 中文名在 <c>typeName</c> 下按语言代码分列（<c>typeName.zh</c>）。
/// 这里只取导入<b>真正用到</b>的字段，不把整份 YAML 建成对象图 ——
/// 50219 个类型的完整对象图会占几百 MB 内存。
/// </para>
/// <para>
/// 只取导入真正用到的字段，不建成完整对象图 —— 50219 个类型的对象图会占几百 MB。
/// </para>
/// </remarks>
public sealed class SdeYamlSource : ISdeSource
{
    private readonly string _root;

    /// <summary>创建读取器。</summary>
    /// <param name="root">解压后的根目录。</param>
    public SdeYamlSource(string root)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(root);
        _root = root;
    }

    /// <inheritdoc />
    public bool IsAvailable => FindTypesFile() is not null;

    /// <summary>找 typeIDs.yaml；新版在 fsd/ 下，老版在根目录。</summary>
    /// <remarks>
    /// **两个文件名都试**：CCP 在不同时期用过 typeIDs.yaml 与 types.yaml，
    /// 只认一个会在换成另一版 SDE 时报「找不到数据」。
    /// </remarks>
    private string? FindTypesFile()
    {
        foreach (var candidate in new[]
        {
            Path.Combine(_root, "fsd", "typeIDs.yaml"),
            Path.Combine(_root, "fsd", "types.yaml"),
            Path.Combine(_root, "typeIDs.yaml"),
            Path.Combine(_root, "types.yaml"),
        })
        {
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }

        return null;
    }

    /// <inheritdoc />
    public Task<IReadOnlyList<SdeItem>> ReadItemsAsync(CancellationToken cancellationToken = default)
    {
        var path = FindTypesFile()
            ?? throw new InvalidOperationException("找不到 typeIDs.yaml，SDE 可能未解压或不完整。");

        var items = new List<SdeItem>();

        using var reader = new StreamReader(path);
        var yaml = new YamlStream();

        // **必须整份加载**：YamlStream 不支持逐节点流式读取，而这文件是单文档。
        yaml.Load(reader);

        if (yaml.Documents.Count == 0
            || yaml.Documents[0].RootNode is not YamlMappingNode root)
        {
            return Task.FromResult<IReadOnlyList<SdeItem>>(items);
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

            items.Add(new SdeItem(
                typeId,
                GetString(body, "name")?.Get("en"),
                GetString(body, "name")?.Get("zh"),
                GetInt(body, "groupID"),
                GetInt(body, "marketGroupID"),
                GetBool(body, "published") ?? false));
        }

        return Task.FromResult<IReadOnlyList<SdeItem>>(items);
    }

    /// <summary>取一个标量字符串。</summary>
    private static YamlLocalized? GetString(YamlMappingNode body, string key)
    {
        if (!body.Children.TryGetValue(new YamlScalarNode(key), out var node))
        {
            return null;
        }

        // 有的字段直接是字符串，有的是 {en, zh} 映射 —— 两种都要能读。
        if (node is YamlScalarNode scalar)
        {
            // 纯字符串（老版 SDE 格式）：只有一种值，对所有语言都返回它。
            return scalar.Value is { } single
                ? new YamlLocalized(new Dictionary<string, string>(StringComparer.Ordinal) { [string.Empty] = single })
                : null;
        }

        if (node is YamlMappingNode mapping)
        {
            // **读整份语言映射**，不写死 en/zh。
            // SDE 的 name 字段有 de/en/es/fr/ja/ko/ru/zh 八种语言；
            // 只取两个会让 Get("ja") 静默返回英文 —— 那是硬编码语言最典型的失败形态：
            // 不报错、不警告，只是给了另一种语言的名字。
            var all = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (var entry in mapping.Children)
            {
                if (entry.Key is YamlScalarNode keyNode
                    && entry.Value is YamlScalarNode valueNode
                    && !string.IsNullOrEmpty(keyNode.Value)
                    && !string.IsNullOrEmpty(valueNode.Value))
                {
                    all[keyNode.Value] = valueNode.Value;
                }
            }

            return new YamlLocalized(all);
        }

        return null;
    }

    private static string? GetScalar(YamlMappingNode node, string key)
        => node.Children.TryGetValue(new YamlScalarNode(key), out var value)
            && value is YamlScalarNode scalar
            ? scalar.Value
            : null;

    private static int? GetInt(YamlMappingNode body, string key)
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

    private static bool? GetBool(YamlMappingNode body, string key)
    {
        if (!body.Children.TryGetValue(new YamlScalarNode(key), out var node)
            || node is not YamlScalarNode scalar
            || scalar.Value is not { } text)
        {
            return null;
        }

        return bool.TryParse(text, out var value) ? value : null;
    }

    /// <summary>本地化字符串集合：语言代码 → 值。</summary>
    /// <remarks>
    /// <para>
    /// **这里曾经写死成 (En, Zh) 两字段，Get(lang) => lang == "zh" ? Zh : En** ——
    /// 于是 Get("ja") 静默返回英文。那正是 Q1 要求避免的失败形态：
    /// 硬编码语言不会报错，只会给出另一种语言的名字。
    /// </para>
    /// <para>
    /// 现在保留整份映射，按请求的语言取；取不到时按回退顺序找。
    /// 空字符串键存放「整份只有一个值」的老版格式，它对任何语言都适用。
    /// </para>
    /// </remarks>
    /// <remarks>
    /// **internal 而非 private**：多语言取值是 Q1 的验收点，需要有测试覆盖它。
    /// 这不是为了测试而放宽可见性 —— 它是一个独立可验的行为契约。
    /// </remarks>
    internal readonly record struct YamlLocalized(IReadOnlyDictionary<string, string> Values)
    {
        /// <summary>回退顺序：先英文（SDE 一定有），再中文。</summary>
        /// <remarks>只是**回退**顺序，不是「支持的语言列表」—— 支持哪些由 SDE 给什么决定。</remarks>
        private static readonly string[] FallbackOrder = ["en", "zh"];

        /// <summary>按语言取；取不到按回退顺序找。</summary>
        /// <param name="lang">语言代码（如 zh / en / ja）。</param>
        /// <returns>该语言的值；全都没有时返回 null。</returns>
        /// <remarks>纯函数，无副作用。</remarks>
        public string? Get(string lang)
        {
            if (Values.TryGetValue(lang, out var exact))
            {
                return exact;
            }

            // 老版格式：整份只有一个值，对任何语言都适用。
            if (Values.TryGetValue(string.Empty, out var single))
            {
                return single;
            }

            foreach (var fallback in FallbackOrder)
            {
                if (Values.TryGetValue(fallback, out var value))
                {
                    return value;
                }
            }

            return null;
        }

        /// <summary>这份数据实际有哪几种语言。</summary>
        /// <returns>语言代码（不含空串）。</returns>
        /// <remarks>纯函数。用于诊断「换语言后为什么还是英文」这类问题。</remarks>
        public IReadOnlyCollection<string> Languages
            => Values.Keys.Where(k => k.Length > 0).ToArray();
    }
}
