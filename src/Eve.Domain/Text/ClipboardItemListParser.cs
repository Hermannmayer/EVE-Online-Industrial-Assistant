// 游戏内复制出来的物品清单文本解析：纯函数，不碰 IO、框架与数据库。

using System.Globalization;
using System.Text;

namespace Eve.Domain.Text;

/// <summary>剪贴板清单里的一行物品。</summary>
/// <param name="Name">物品名，已去除首尾空白与尾部堆叠星号。</param>
/// <param name="Quantity">该行数量，恒为正整数。</param>
public sealed record ParsedClipboardItem(string Name, long Quantity);

/// <summary>一段剪贴板文本的解析结果。</summary>
/// <param name="Items">解析出的物品行，保持原文顺序；同名多堆不合并。</param>
/// <param name="Recognized">是否至少解析出一行；为 false 时 <paramref name="Items"/> 必为空。</param>
public sealed record ClipboardParseResult(IReadOnlyList<ParsedClipboardItem> Items, bool Recognized);

/// <summary>
/// 从 EVE 游戏内复制的物品清单文本（架构文档 §4.2）。认不出就整段放弃，
/// 由调用方据此静默忽略，而不是猜出一份假清单。
/// </summary>
public static class ClipboardItemListParser
{
    private static readonly ClipboardParseResult Unrecognized =
        new(Array.Empty<ParsedClipboardItem>(), false);

    private static readonly char[] QuantitySeparators = [',', '，', '_'];

    /// <summary>解析一整段剪贴板文本。</summary>
    /// <param name="raw">
    /// 剪贴板原文。每行形如「物品名 TAB 数量」或「物品名 空白 数量」，数量可带千分位逗号；
    /// 空行与无法解析的行跳过。
    /// </param>
    /// <returns>
    /// 解析结果：<see cref="ClipboardParseResult.Items"/> 按原文顺序排列，
    /// <see cref="ClipboardParseResult.Recognized"/> 表示这段文本是否认得出来。
    /// </returns>
    /// <remarks>副作用：无。原文为空或一行都解析不出时返回两份空结果且 Recognized 为 false。</remarks>
    /// <exception cref="ArgumentNullException"><paramref name="raw"/> 为 null。</exception>
    public static ClipboardParseResult Parse(string raw)
    {
        ArgumentNullException.ThrowIfNull(raw);

        var items = new List<ParsedClipboardItem>();
        foreach (var line in raw.Split('\n'))
        {
            var item = ParseLine(line);
            if (item is not null)
            {
                items.Add(item);
            }
        }

        return items.Count == 0 ? Unrecognized : new ClipboardParseResult(items, true);
    }

    private static ParsedClipboardItem? ParseLine(string line)
    {
        var trimmed = line.Trim();
        if (trimmed.Length == 0)
        {
            return null;
        }

        return trimmed.Contains('\t', StringComparison.Ordinal) ? ParseTabbedLine(trimmed) : ParseSpacedLine(trimmed);
    }

    private static ParsedClipboardItem? ParseTabbedLine(string line)
    {
        var columns = line.Split('\t');
        var name = CleanName(columns[0]);
        if (name.Length == 0)
        {
            return null;
        }

        for (var i = 1; i < columns.Length; i++)
        {
            if (TryParseQuantity(columns[i], out var quantity))
            {
                return new ParsedClipboardItem(name, quantity);
            }
        }

        return null;
    }

    private static ParsedClipboardItem? ParseSpacedLine(string line)
    {
        var boundary = line.Length - 1;
        while (boundary > 0 && !char.IsWhiteSpace(line[boundary]))
        {
            boundary--;
        }

        if (boundary <= 0 || !char.IsWhiteSpace(line[boundary]))
        {
            return null;
        }

        var name = CleanName(line[..boundary]);
        if (name.Length == 0 || !TryParseQuantity(line[(boundary + 1)..], out var quantity))
        {
            return null;
        }

        return new ParsedClipboardItem(name, quantity);
    }

    private static string CleanName(string name)
    {
        var trimmed = name.Trim();
        var end = trimmed.Length;
        while (end > 0 && trimmed[end - 1] == '*')
        {
            end--;
        }

        return end == 0 ? string.Empty : trimmed[..end].TrimEnd();
    }

    private static bool TryParseQuantity(string field, out long quantity)
    {
        quantity = 0;

        var trimmed = field.Trim();
        if (trimmed.Length == 0)
        {
            return false;
        }

        var digits = new StringBuilder(trimmed.Length);
        foreach (var ch in trimmed)
        {
            if (Array.IndexOf(QuantitySeparators, ch) < 0 && !char.IsWhiteSpace(ch))
            {
                digits.Append(ch);
            }
        }

        return digits.Length != 0
            && long.TryParse(digits.ToString(), NumberStyles.None, CultureInfo.InvariantCulture, out quantity)
            && quantity > 0;
    }
}
