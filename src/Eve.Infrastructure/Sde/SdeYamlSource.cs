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
            return new YamlLocalized(scalar.Value, null);
        }

        if (node is YamlMappingNode mapping)
        {
            return new YamlLocalized(
                GetScalar(mapping, "en"),
                GetScalar(mapping, "zh"));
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

    /// <summary>本地化字符串对。</summary>
    /// <param name="En">英文。</param>
    /// <param name="Zh">中文。</param>
    private readonly record struct YamlLocalized(string? En, string? Zh)
    {
        /// <summary>按语言取。</summary>
        /// <param name="lang">语言代码。</param>
        /// <returns>该语言的值。</returns>
        public string? Get(string lang) => lang == "zh" ? Zh : En;
    }
}
