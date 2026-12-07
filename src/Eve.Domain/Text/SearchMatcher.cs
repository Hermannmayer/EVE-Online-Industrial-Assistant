// 搜索匹配的纯函数：大小写不敏感的多关键词子串比对，不做分词与索引。

namespace Eve.Domain.Text;

/// <summary>
/// 搜索框的匹配规则（架构文档 §5.4）：大小写不敏感、忽略首尾空白、空查询匹配一切，
/// 空格分隔的多个关键词必须全部命中。中文不分词，直接做子串包含。
/// </summary>
public static class SearchMatcher
{
    /// <summary>判断候选文本是否命中查询串。</summary>
    /// <param name="query">查询串；首尾空白忽略，其中按空白切开的每一段都是必须命中的关键词。</param>
    /// <param name="candidate">被搜索的文本，原样参与子串比对，不做规范化。</param>
    /// <returns>
    /// 查询为 null、空串或全为空白时恒为 true；查询有内容时，仅当每个关键词都出现在候选文本中才为 true，
    /// 候选文本为 null 或空则为 false。
    /// </returns>
    /// <remarks>副作用：无。关键词按空白（含全角空格与制表符）切分，大小写差异按序数规则忽略。</remarks>
    public static bool IsMatch(string? query, string? candidate)
    {
        if (string.IsNullOrWhiteSpace(query))
        {
            return true;
        }

        if (string.IsNullOrEmpty(candidate))
        {
            return false;
        }

        foreach (var keyword in query.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            if (!candidate.Contains(keyword, StringComparison.OrdinalIgnoreCase))
            {
                return false;
            }
        }

        return true;
    }
}
