using System.Globalization;

namespace Eve.Domain.Text;

/// <summary>全软件统一剪贴板导出格式化协议（设计书第 13 章 §3）。</summary>
public static class ClipboardTextFormat
{
    /// <summary>估价页卖价/买价导出：千分位取整数字（如 123,456）。</summary>
    public static string FormatRoundedIsk(double total)
        => Math.Round(total).ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>填料总表全量缺口：EVE 游戏内多重购买格式（每行 "{name}* {gap:.0f}"）。</summary>
    public static string FormatEveMultibuy(IEnumerable<(string Name, double Gap)> items)
    {
        ArgumentNullException.ThrowIfNull(items);
        var lines = items
            .Where(x => !string.IsNullOrWhiteSpace(x.Name) && x.Gap > 0)
            .Select(x => $"{x.Name}* {Math.Ceiling(x.Gap).ToString("F0", CultureInfo.InvariantCulture)}");
        return string.Join("\n", lines);
    }

    /// <summary>填料总表复制单行 TSV："{name}\t{gap:,.0f}"。</summary>
    public static string FormatMaterialRowTsv(string name, double gap)
        => $"{name}\t{Math.Round(gap).ToString("N0", CultureInfo.InvariantCulture)}";

    /// <summary>对比弹窗复制整行：单行 \t 分隔 TSV。</summary>
    public static string FormatTsvRow(IEnumerable<string?> cells)
    {
        ArgumentNullException.ThrowIfNull(cells);
        return string.Join("\t", cells.Select(c => c ?? string.Empty));
    }

    /// <summary>对比弹窗复制全部：标准 RFC-4180 CSV。</summary>
    public static string FormatCsv(IEnumerable<IEnumerable<string?>> rows)
    {
        ArgumentNullException.ThrowIfNull(rows);
        return string.Join("\n", rows.Select(row => string.Join(",", row.Select(EscapeCsvCell))));
    }

    /// <summary>仓库页多选复制名称 / 复制 Type ID：\n 换行拼接。</summary>
    public static string FormatNewlineList(IEnumerable<string?> values)
    {
        ArgumentNullException.ThrowIfNull(values);
        return string.Join("\n", values.Where(v => !string.IsNullOrEmpty(v)));
    }

    /// <summary>详情页复制卖/买单价：精确价格数字字符串。</summary>
    public static string FormatExactPrice(double price)
        => price.ToString("0.##", CultureInfo.InvariantCulture);

    private static string EscapeCsvCell(string? value)
    {
        var text = value ?? string.Empty;
        if (text.IndexOfAny([',', '"', '\n', '\r']) >= 0)
        {
            return "\"" + text.Replace("\"", "\"\"", StringComparison.Ordinal) + "\"";
        }

        return text;
    }
}
