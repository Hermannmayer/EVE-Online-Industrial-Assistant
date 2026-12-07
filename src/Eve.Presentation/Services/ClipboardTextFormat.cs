// 剪贴板复制文本的格式化规则：表格转制表符文本与显示文本转纯数字，都是纯函数。

using System.Globalization;
using System.Text;

namespace Eve.Presentation.Services;

/// <summary>
/// 复制到剪贴板的文本格式（架构文档 §5.4）。沿用旧版口径：显示文本带千分位，
/// 粘进游戏输入框时改用 <see cref="ToPlainNumber"/> 的纯数字变体。
/// </summary>
public static class ClipboardTextFormat
{
    /// <summary>折算纯数字时要从尾部剥离的单位后缀，循环剥离直到末尾不再是单位。</summary>
    private static readonly string[] UnitSuffixes = ["m3", "m³", "isk", "星币", "%", "％"];

    private const NumberStyles PlainNumberStyles = NumberStyles.AllowLeadingSign | NumberStyles.AllowDecimalPoint;

    /// <summary>把若干行单元格文本拼成制表符分隔的文本，供整表、整行与多选复制复用。</summary>
    /// <param name="rows">逐行的单元格文本，列顺序由调用方决定。</param>
    /// <returns>每行以 \n 结尾、单元格之间以 \t 分隔的文本；没有任何行时返回空字符串。</returns>
    /// <remarks>副作用：无。行数不补齐，短行按原样输出，不做列对齐填充。</remarks>
    public static string ToTsv(IEnumerable<IReadOnlyList<string>> rows)
    {
        ArgumentNullException.ThrowIfNull(rows);

        var builder = new StringBuilder();
        foreach (var row in rows)
        {
            ArgumentNullException.ThrowIfNull(row);

            for (var i = 0; i < row.Count; i++)
            {
                if (i > 0)
                {
                    builder.Append('\t');
                }

                builder.Append(row[i]);
            }

            builder.Append('\n');
        }

        return builder.ToString();
    }

    /// <summary>把单元格的显示文本折算成可直接粘进游戏输入框的纯数字。</summary>
    /// <param name="displayed">显示文本，例如 <c>1,234</c>、<c>12.50%</c>、<c>-10,000 星币</c>、<c>0 m³</c>。</param>
    /// <returns>
    /// 去掉千分位逗号与尾部单位后的数字文本，例如 <c>1234</c>；文本本身不是数字时原样返回去空白后的内容，
    /// 由调用方决定是否放弃复制。
    /// </returns>
    /// <remarks>
    /// 副作用：无。只认旧版的显示口径 —— 逗号作千分位、点作小数点、单位只出现在尾部；
    /// 空字符串返回空字符串。
    /// </remarks>
    public static string ToPlainNumber(string displayed)
    {
        ArgumentNullException.ThrowIfNull(displayed);

        var trimmed = displayed.Trim();
        if (trimmed.Length == 0)
        {
            return string.Empty;
        }

        var candidate = RemoveGroupingSeparators(TrimUnitSuffixes(trimmed));
        return decimal.TryParse(candidate, PlainNumberStyles, CultureInfo.InvariantCulture, out var value)
            ? value.ToString(CultureInfo.InvariantCulture)
            : trimmed;
    }

    private static string TrimUnitSuffixes(string value)
    {
        var trimmed = value.TrimEnd();

        while (true)
        {
            var matched = false;
            foreach (var suffix in UnitSuffixes)
            {
                if (!trimmed.EndsWith(suffix, StringComparison.OrdinalIgnoreCase))
                {
                    continue;
                }

                trimmed = trimmed[..^suffix.Length].TrimEnd();
                matched = true;
                break;
            }

            if (!matched)
            {
                return trimmed;
            }
        }
    }

    private static string RemoveGroupingSeparators(string value)
    {
        var builder = new StringBuilder(value.Length);
        foreach (var ch in value)
        {
            if (ch is ',' or '，' or '_' or ' ' or '\t' or '\u00A0' or '\u3000')
            {
                continue;
            }

            builder.Append(ch);
        }

        return builder.ToString();
    }
}
