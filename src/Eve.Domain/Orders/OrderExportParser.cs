using System.Globalization;
using System.Text.RegularExpressions;

namespace Eve.Domain.Orders;

/// <summary>One order parsed from the in-game export.</summary>
/// <param name="OrderId">Order id.</param>
/// <param name="IsBuy">True for a buy order.</param>
/// <param name="Price">Unit price.</param>
/// <param name="VolumeTotal">Quantity originally listed.</param>
/// <param name="VolumeRemain">Quantity still available.</param>
/// <param name="LocationId">Station or structure id.</param>
/// <param name="LocationName">Station or structure name.</param>
/// <param name="TypeId">Item type id.</param>
/// <param name="TypeName">Item name.</param>
/// <param name="Issued">Issue timestamp as exported.</param>
/// <param name="Duration">Duration in days.</param>
/// <param name="CharId">Owning character id.</param>
/// <param name="IsCorp">True when the order belongs to a corporation.</param>
public sealed record ParsedOrder(
    long OrderId,
    bool IsBuy,
    double Price,
    long VolumeTotal,
    long VolumeRemain,
    long LocationId,
    string LocationName,
    int TypeId,
    string TypeName,
    string Issued,
    int Duration,
    long CharId,
    bool IsCorp);

/// <summary>Result of parsing an order export file.</summary>
/// <param name="Orders">Parsed orders.</param>
/// <param name="Skipped">Lines that could not be recognised as an order.</param>
/// <param name="UsedHeader">Whether the file had a recognisable header row.</param>
public sealed record OrderExportResult(
    IReadOnlyList<ParsedOrder> Orders,
    int Skipped,
    bool UsedHeader);

/// <summary>Parses the order export the game writes to disk.</summary>
/// <remarks>
/// <para>
/// Ported from v1 <c>services/order_export.py</c>. The file comes from
/// "Wallet -> Orders -> Export" and is a local CSV, so this is a pure function: no
/// database, no clock.
/// </para>
/// <para>
/// **Never throws.** A malformed file yields fewer orders and a larger skip count, not
/// an exception: the user picked a file and expects either orders or a clear count, and
/// this runs inside a dialog where an exception would only produce a stack trace.
/// </para>
/// <para>
/// Two paths, in order: header-driven (column names can be in any order, any case,
/// with or without underscores, and may be localised), then a heuristic fallback for
/// files whose header is unrecognisable.
/// </para>
/// </remarks>
public static class OrderExportParser
{
    /// <summary>Column-name aliases, keyed by normalised name.</summary>
    /// <remarks>
    /// Both English and Chinese headers appear in real exports depending on client
    /// language, so neither set alone is enough.
    /// </remarks>
    private static readonly Dictionary<string, string> FieldByAlias = BuildAliases();

    private static readonly HashSet<string> BuyTokens = new(StringComparer.OrdinalIgnoreCase)
    {
        "buy", "b", "买", "买单", "买入",
    };

    private static readonly HashSet<string> SellTokens = new(StringComparer.OrdinalIgnoreCase)
    {
        "sell", "s", "卖", "卖单", "卖出",
    };

    private static readonly Regex NumberPattern = new("[+-]?(?:\\d+\\.?\\d*|\\.\\d+)", RegexOptions.Compiled);

    private static readonly Regex DurationPattern = new(
        "^(\\d+)\\s*(?:\\u5929|\\u65e5|\\u5c0f\\u65f6|\\u65f6|hour|hours|day|days|d|h)$",
        RegexOptions.Compiled | RegexOptions.IgnoreCase);

    private static readonly Regex LocalizedPattern = new(
        "<localized[^>]*>(.*?)</localized>",
        RegexOptions.Compiled | RegexOptions.IgnoreCase | RegexOptions.Singleline);

    private static readonly Regex HintPattern = new(
        "hint=\"([^\"]*)\"",
        RegexOptions.Compiled | RegexOptions.IgnoreCase);

    /// <summary>Parse an exported order file.</summary>
    /// <param name="text">File contents.</param>
    /// <returns>Parsed orders plus counts. Never throws.</returns>
    public static OrderExportResult Parse(string? text)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return new OrderExportResult([], 0, false);
        }

        var lines = text.Replace("\r\n", "\n", StringComparison.Ordinal)
            .Replace('\r', '\n')
            .Split('\n');

        // A UTF-8 BOM survives into the first column name and makes the header
        // unrecognisable, silently degrading the whole file to the heuristic path.
        var first = lines.Length > 0 ? lines[0].TrimStart('\uFEFF') : string.Empty;
        var columns = MapHeader(first);
        var usedHeader = columns.Count > 0;
        var startLine = usedHeader ? 1 : 0;

        var orders = new List<ParsedOrder>();
        var skipped = 0;

        for (var i = startLine; i < lines.Length; i++)
        {
            var line = lines[i];
            if (string.IsNullOrWhiteSpace(line))
            {
                continue;
            }

            var cells = SplitCells(line);
            var order = usedHeader ? FromHeader(cells, columns) : FromHeuristic(cells);
            if (order is null)
            {
                skipped++;
                continue;
            }

            orders.Add(order);
        }

        return new OrderExportResult(orders, skipped, usedHeader);
    }

    private static Dictionary<int, string> MapHeader(string line)
    {
        var result = new Dictionary<int, string>();
        var cells = SplitCells(line);
        for (var i = 0; i < cells.Count; i++)
        {
            var normalised = Normalise(cells[i]);
            if (FieldByAlias.TryGetValue(normalised, out var field))
            {
                result[i] = field;
            }
        }

        // One recognised column is not a header -- that would misread a data row.
        return result.Count >= 2 ? result : [];
    }

    private static ParsedOrder? FromHeader(List<string> cells, Dictionary<int, string> columns)
    {
        var values = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var (index, field) in columns)
        {
            if (index < cells.Count)
            {
                values[field] = CleanValue(cells[index]);
            }
        }

        var orderId = ToLong(values.GetValueOrDefault("order_id"));
        if (orderId <= 0)
        {
            return null;
        }

        return new ParsedOrder(
            orderId,
            ToBool(values.GetValueOrDefault("is_buy")),
            ToDouble(values.GetValueOrDefault("price")),
            ToLong(values.GetValueOrDefault("volume_total")),
            ToLong(values.GetValueOrDefault("volume_remain")),
            ToLong(values.GetValueOrDefault("location_id")),
            values.GetValueOrDefault("location_name") ?? string.Empty,
            (int)ToLong(values.GetValueOrDefault("type_id")),
            values.GetValueOrDefault("type_name") ?? string.Empty,
            values.GetValueOrDefault("issued") ?? string.Empty,
            (int)ToLong(values.GetValueOrDefault("duration")),
            ToLong(values.GetValueOrDefault("char_id")),
            ToBool(values.GetValueOrDefault("is_corp")));
    }

    /// <summary>Fallback for files whose header cannot be read.</summary>
    /// <param name="cells">Row cells.</param>
    /// <returns>An order, or null when the row is not recognisable.</returns>
    /// <remarks>
    /// v1's rule, kept as-is: the largest integer is the order id, a decimal is the
    /// price, buy/sell words give the direction. Anything ambiguous is skipped rather
    /// than guessed, because a wrong order id silently corrupts the stored position.
    /// </remarks>
    private static ParsedOrder? FromHeuristic(List<string> cells)
    {
        long orderId = 0;
        double price = 0;
        var integers = new List<long>();
        bool? isBuy = null;
        var typeName = string.Empty;
        var locationName = string.Empty;
        var issued = string.Empty;
        var duration = 0;

        foreach (var raw in cells)
        {
            var cell = CleanValue(raw);
            if (cell.Length == 0)
            {
                continue;
            }

            if (BuyTokens.Contains(cell))
            {
                isBuy = true;
                continue;
            }

            if (SellTokens.Contains(cell))
            {
                isBuy = false;
                continue;
            }

            var durationMatch = DurationPattern.Match(cell);
            if (durationMatch.Success)
            {
                duration = (int)ToLong(durationMatch.Groups[1].Value);
                continue;
            }

            // Timestamps and names carry no digits-only signal; keep them as text.
            if (cell.Contains('-', StringComparison.Ordinal) && cell.Contains(':', StringComparison.Ordinal))
            {
                issued = cell;
                continue;
            }

            var numberMatch = NumberPattern.Match(cell.Replace(",", string.Empty, StringComparison.Ordinal));
            if (!numberMatch.Success)
            {
                if (typeName.Length == 0)
                {
                    typeName = cell;
                }
                else if (locationName.Length == 0)
                {
                    locationName = cell;
                }

                continue;
            }

            var token = numberMatch.Value;
            if (token.Contains('.', StringComparison.Ordinal))
            {
                price = ToDouble(token);
            }
            else
            {
                integers.Add(ToLong(token));
            }
        }

        if (integers.Count > 0)
        {
            orderId = integers.Max();
            integers.Remove(orderId);
        }

        if (orderId <= 0)
        {
            return null;
        }

        var volumeTotal = integers.Count > 0 ? integers[0] : 0;
        var volumeRemain = integers.Count > 1 ? integers[1] : volumeTotal;

        return new ParsedOrder(
            orderId,
            isBuy ?? false,
            price,
            volumeTotal,
            volumeRemain,
            0,
            locationName,
            0,
            typeName,
            issued,
            duration,
            0,
            false);
    }

    private static List<string> SplitCells(string line)
    {
        // Comma or tab; the game uses comma, but a tab-separated paste is common enough.
        var separator = line.Contains('\t', StringComparison.Ordinal) && line.Contains(',', StringComparison.Ordinal)
            ? '\t'
            : line.Contains('\t', StringComparison.Ordinal) ? '\t' : ',';

        return line.Split(separator).Select(c => c.Trim().Trim('"')).ToList();
    }

    /// <summary>Strip the in-game <c>&lt;localized&gt;</c> wrapper.</summary>
    /// <param name="raw">Raw cell.</param>
    /// <returns>The name inside the tag, or the hint, or the raw value.</returns>
    /// <remarks>
    /// The client wraps localised names as
    /// <c>&lt;localized hint="Jita IV">吉他 IV*&lt;/localized&gt;</c>. Storing that markup
    /// verbatim would show a tag soup in the location column. The trailing asterisk is
    /// the client's placeholder, not part of the name.
    /// </remarks>
    private static string CleanValue(string raw)
    {
        var text = raw.Trim();
        var match = LocalizedPattern.Match(text);
        if (match.Success)
        {
            var inner = match.Groups[1].Value.Trim();
            if (inner.Length > 0)
            {
                return inner.TrimEnd('*').Trim();
            }

            var hint = HintPattern.Match(text);
            return hint.Success ? hint.Groups[1].Value.Trim() : text;
        }

        return text.TrimEnd('*').Trim();
    }

    private static string Normalise(string name)
        => Regex.Replace(name.Trim().TrimStart('\uFEFF').ToLowerInvariant(), "[\\s_]", string.Empty);

    private static long ToLong(string? text)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return 0;
        }

        var cleaned = text.Replace(",", string.Empty, StringComparison.Ordinal);
        var match = NumberPattern.Match(cleaned);
        if (!match.Success)
        {
            return 0;
        }

        return long.TryParse(match.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value)
            ? value
            : (long)ToDouble(match.Value);
    }

    private static double ToDouble(string? text)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return 0;
        }

        var cleaned = text.Replace(",", string.Empty, StringComparison.Ordinal);
        var match = NumberPattern.Match(cleaned);
        return match.Success
            && double.TryParse(match.Value, NumberStyles.Float, CultureInfo.InvariantCulture, out var value)
            ? value
            : 0;
    }

    private static bool ToBool(string? text)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return false;
        }

        var value = text.Trim();
        if (BuyTokens.Contains(value))
        {
            return true;
        }

        return value.Equals("1", StringComparison.Ordinal)
            || value.Equals("true", StringComparison.OrdinalIgnoreCase)
            || value.Equals("yes", StringComparison.OrdinalIgnoreCase);
    }

    private static Dictionary<string, string> BuildAliases()
    {
        var map = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["orderid"] = "order_id", ["order"] = "order_id",
            ["bid"] = "is_buy", ["isbuy"] = "is_buy", ["buy"] = "is_buy",
            ["direction"] = "is_buy", ["方向"] = "is_buy", ["买卖"] = "is_buy",
            ["price"] = "price", ["单价"] = "price",
            ["volentered"] = "volume_total", ["volumetotal"] = "volume_total",
            ["quantity"] = "volume_total", ["qty"] = "volume_total",
            ["挂单量"] = "volume_total", ["数量"] = "volume_total",
            ["volremaining"] = "volume_remain", ["volumeremaining"] = "volume_remain",
            ["remaining"] = "volume_remain", ["remain"] = "volume_remain",
            ["剩余"] = "volume_remain", ["余量"] = "volume_remain",
            ["stationid"] = "location_id", ["locationid"] = "location_id",
            ["station"] = "location_id",
            ["stationname"] = "location_name", ["location"] = "location_name",
            ["locationname"] = "location_name", ["位置"] = "location_name",
            ["typeid"] = "type_id", ["itemid"] = "type_id",
            ["typename"] = "type_name", ["item"] = "type_name",
            ["itemname"] = "type_name", ["物品名称"] = "type_name", ["名称"] = "type_name",
            ["issued"] = "issued", ["issueddate"] = "issued", ["issuetime"] = "issued",
            ["时间"] = "issued", ["发布日期"] = "issued",
            ["duration"] = "duration", ["有效期"] = "duration",
            ["charid"] = "char_id", ["characterid"] = "char_id", ["角色id"] = "char_id",
            ["iscorp"] = "is_corp", ["iscorporation"] = "is_corp", ["军团"] = "is_corp",
        };

        return map;
    }
}