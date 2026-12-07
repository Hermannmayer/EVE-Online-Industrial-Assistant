namespace Eve.Domain.Sde;

/// <summary>SDE 里的一个本地化名称：**语言代码 → 文本**。</summary>
/// <remarks>
/// <para>
/// **不写死 en/zh**：SDE 的 <c>name</c> 实际有 de/en/es/fr/ja/ko/ru/zh 八种语言，
/// 写死两个键的代码在换语言时会静默给出空值 —— 那是本类要消灭的一类问题。
/// </para>
/// <para>
/// 用只读字典而不是独立字段：新增语言不需要改结构，也不需要改任何调用点。
/// </para>
/// </remarks>
public sealed class SdeLocalizedName
{
    /// <summary>空名称。</summary>
    public static SdeLocalizedName Empty { get; } = new(new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase));

    private readonly IReadOnlyDictionary<string, string> _byLanguage;

    /// <summary>由「语言 → 文本」构造。</summary>
    /// <param name="byLanguage">语言代码到文本的映射；null 视为空。</param>
    public SdeLocalizedName(IReadOnlyDictionary<string, string>? byLanguage)
        => _byLanguage = byLanguage ?? new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

    /// <summary>可用的语言代码。</summary>
    /// <remarks>转成数组：<c>Keys</c> 只保证 IEnumerable，直接暴露会让调用方每次多一次物化。</remarks>
    public IReadOnlyCollection<string> Languages => _byLanguage.Keys.ToArray();

    /// <summary>是否没有任何可用文本。</summary>
    public bool IsEmpty => _byLanguage.Count == 0;

    /// <summary>按偏好顺序取第一个非空文本。</summary>
    /// <param name="preferred">首选语言（如 <c>zh</c>）；可空。</param>
    /// <param name="fallbacks">回退语言序列。</param>
    /// <returns>取到的文本；全都没有时返回空串。</returns>
    /// <remarks>
    /// **这是取名字的唯一正路**：任何 <c>if (lang == "zh")</c> 的写法都会在换语言时失效。
    /// 最后还会兜底取任意一种可用语言 —— 有名字总比空着好，用户至少能搜到。
    /// 纯函数，无副作用。
    /// </remarks>
    public string Pick(string? preferred, params string[] fallbacks)
    {
        if (!string.IsNullOrWhiteSpace(preferred) && TryGet(preferred, out var first))
        {
            return first;
        }

        foreach (var language in fallbacks)
        {
            if (TryGet(language, out var text))
            {
                return text;
            }
        }

        // 兜底：任意一种可用语言。
        foreach (var text in _byLanguage.Values)
        {
            if (!string.IsNullOrWhiteSpace(text))
            {
                return text;
            }
        }

        return string.Empty;
    }

    private bool TryGet(string language, out string text)
    {
        if (_byLanguage.TryGetValue(language, out var found) && !string.IsNullOrWhiteSpace(found))
        {
            text = found;
            return true;
        }

        text = string.Empty;
        return false;
    }
}

/// <summary>当前界面语言的来源。</summary>
/// <remarks>
/// 语言代码集中在这里，不散落在各处 —— 这是「不硬编码语言」的落地点。
/// 将来接设置页时只换这个实现，解析与查询层一行都不用改。
/// </remarks>
public interface ILanguageProvider
{
    /// <summary>当前语言代码（如 <c>zh</c>）。</summary>
    string Current { get; }

    /// <summary>回退语言序列。</summary>
    IReadOnlyList<string> Fallbacks { get; }
}
