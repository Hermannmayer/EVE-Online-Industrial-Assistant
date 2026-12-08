using System.Globalization;
using System.Text.RegularExpressions;

namespace Eve.Domain.Inventory;

/// <summary>剪贴板里解析出的一行物品。</summary>
/// <param name="Name">物品名（已去掉尾部星号）。</param>
/// <param name="Quantity">数量。</param>
public readonly record struct ClipboardItem(string Name, int Quantity);

/// <summary>导入模式。</summary>
public enum ImportMode
{
    /// <summary>增量累加：本次数量加到现在的基础上（只增不减）。</summary>
    Incremental,

    /// <summary>全量同步：本次数量就是目标数量（可增可减）。</summary>
    Full,
}

/// <summary>EVE 游戏剪贴板的解析与导入计算。</summary>
/// <remarks>
/// <para>
/// 从 v1 的 <c>services/inventory_import.py</c> 移植的**纯函数**部分。
/// 这是 v1 最常用的入库方式：游戏里选中物品 Ctrl+C，回来点一下按钮就入库。
/// 移植前 v2 只能靠手工输 type_id 数字，那是体验倒退。
/// </para>
/// <para>
/// **格式的两种形态**：EVE 复制出来是 Tab 分隔，但用户从别处转一手就变成空格，
/// 而且物品名内部本身有单空格（「三钛合金 II」），所以空格形态必须按
/// **连续 ≥2 个空格**切分，按单空格切会把名字切碎。
/// </para>
/// </remarks>
public static partial class ClipboardImport
{
    /// <summary>表头行里会出现的词，整行跳过。</summary>
    /// <remarks>
    /// 用户复制时常常连表头一起复制。不跳过的话「名称」会被当成一个物品，
    /// 然后它查不到 type_id，在界面上变成一条无法处理的错误行。
    /// </remarks>
    private static readonly HashSet<string> HeaderTokens = new(StringComparer.Ordinal)
    {
        "名称", "物品", "项目", "item", "items", "name", "quantity",
        "数量", "type", "分类", "Item",
    };

    /// <summary>数量列里应跳过的字段（体积/价格不是数量）。</summary>
    /// <remarks>
    /// EVE 复制出来的列里同时有数量和体积、估价。
    /// 若不排除，体积 0.01 m³ 那一列会被 parse 成 0，数量全变 0。
    /// </remarks>
    private static readonly string[] SkipFieldKeywords =
        ["m3", "m³", "星币", "isk", "体积", "volume", "估价", "price"];

    /// <summary>把剪贴板原文解析成物品行。</summary>
    /// <param name="raw">剪贴板原文。</param>
    /// <returns>物品行；空输入返回空集合。</returns>
    /// <remarks>纯函数，无副作用。解析不出来时返回空集合而不是抛异常 —— 剪贴板内容不可控。</remarks>
    public static IReadOnlyList<ClipboardItem> Parse(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw))
        {
            return [];
        }

        var result = new List<ClipboardItem>();

        foreach (var rawLine in raw.Split('\n'))
        {
            var line = rawLine.Trim();
            if (line.Length == 0)
            {
                continue;
            }

            string[] parts;
            if (line.Contains('\t', StringComparison.Ordinal))
            {
                parts = line.Split('\t')
                    .Select(p => p.Trim())
                    .Where(p => p.Length > 0)
                    .ToArray();
            }
            else
            {
                // 按 ≥2 个空格切：物品名内部有单空格，切错了名字就废了。
                parts = TwoOrMoreSpaces().Split(line)
                    .Select(p => p.Trim())
                    .Where(p => p.Length > 0)
                    .ToArray();
            }

            if (parts.Length == 0)
            {
                continue;
            }

            // 尾部星号是「已包装」标记，不属于名字。
            var name = parts[0].TrimEnd('*').Trim();
            if (name.Length == 0 || HeaderTokens.Contains(name))
            {
                continue;
            }

            var quantity = 1;
            foreach (var part in parts.Skip(1))
            {
                if (SkipFieldKeywords.Any(k => part.Contains(k, StringComparison.OrdinalIgnoreCase)))
                {
                    continue;
                }

                // 去掉千分位逗号与内部空格再试：EVE 的「1,000」要能读成 1000。
                var token = part.TrimEnd('*').Replace(",", string.Empty, StringComparison.Ordinal)
                    .Replace(" ", string.Empty, StringComparison.Ordinal);

                if (int.TryParse(token, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed))
                {
                    quantity = parsed;
                    break;
                }
            }

            result.Add(new ClipboardItem(name, quantity));
        }

        return result;
    }

    /// <summary>算单行的 (变化量, 最终数量)。</summary>
    /// <param name="mode">导入模式。</param>
    /// <param name="quantity">本次导入的数量。</param>
    /// <param name="current">机库现有数量。</param>
    /// <returns>变化量与导入后的数量。</returns>
    /// <remarks>
    /// 纯函数。两种模式的区别是语义而不是算法：
    /// 增量是「又买到这些」，全量是「盘完点完还剩这些」。
    /// </remarks>
    public static (int Delta, int Final) ComputeDelta(ImportMode mode, int quantity, int current)
        => mode == ImportMode.Full
            ? (quantity - current, quantity)
            : (quantity, current + quantity);

    /// <summary>把同名物品的多堆合并成一行，数量相加。</summary>
    /// <param name="items">解析出的物品行。</param>
    /// <returns>按名字合并后的行，顺序保持首次出现的位置。</returns>
    /// <remarks>
    /// **必须合并**：EVE 的物品列表里同一种东西可以有多堆（不同属主/来源的堆叠不会自动合并），
    /// 复制出来就是多行同名物品。而全量模式的落库是「把数量设成最终值」——覆盖写，
    /// 不合并的话后一行会把前一行覆盖掉，导致少入库。
    /// 纯函数，无副作用。
    /// </remarks>
    public static IReadOnlyList<ClipboardItem> MergeSameName(IReadOnlyList<ClipboardItem> items)
    {
        ArgumentNullException.ThrowIfNull(items);

        var order = new List<string>();
        var totals = new Dictionary<string, int>(StringComparer.Ordinal);

        foreach (var item in items)
        {
            if (totals.ContainsKey(item.Name))
            {
                totals[item.Name] += item.Quantity;
            }
            else
            {
                totals[item.Name] = item.Quantity;
                order.Add(item.Name);
            }
        }

        return order.Select(name => new ClipboardItem(name, totals[name])).ToList();
    }

    [GeneratedRegex(" {2,}")]
    private static partial Regex TwoOrMoreSpaces();
}
