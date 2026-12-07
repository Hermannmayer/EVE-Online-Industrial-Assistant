using System.Globalization;

namespace Eve.Kernel;

/// <summary>
/// ISK 金额。金额用 decimal 承载，比率与统计量才用 double（架构文档 §4.1）。
/// </summary>
public readonly record struct Isk(decimal Amount) : IComparable<Isk>, IFormattable
{
    public static readonly Isk Zero = new(0m);

    /// <summary>紧凑显示的档位上限：K/M/B/T。</summary>
    private static readonly (decimal Divisor, string Suffix)[] CompactSteps =
    [
        (1_000_000_000_000m, "T"),
        (1_000_000_000m, "B"),
        (1_000_000m, "M"),
        (1_000m, "K"),
    ];

    public static Isk operator +(Isk left, Isk right) => new(left.Amount + right.Amount);

    public static Isk operator -(Isk left, Isk right) => new(left.Amount - right.Amount);

    public static Isk operator -(Isk value) => new(-value.Amount);

    public static bool operator <(Isk left, Isk right) => left.Amount < right.Amount;

    public static bool operator >(Isk left, Isk right) => left.Amount > right.Amount;

    public static bool operator <=(Isk left, Isk right) => left.Amount <= right.Amount;

    public static bool operator >=(Isk left, Isk right) => left.Amount >= right.Amount;

    public int CompareTo(Isk other) => Amount.CompareTo(other.Amount);

    /// <summary>完整千分位显示，两位小数，例如 <c>1,234,567.89</c>。</summary>
    public string ToExactString() => Amount.ToString("#,##0.00", CultureInfo.InvariantCulture);

    /// <summary>紧凑显示：不足 1000 原样，其余取一档后缀并最多两位小数，例如 <c>1.5M</c>。</summary>
    public string ToCompactString()
    {
        var absolute = Math.Abs(Amount);
        if (absolute < 1_000m)
        {
            return Amount.ToString("0.##", CultureInfo.InvariantCulture);
        }

        foreach (var (divisor, suffix) in CompactSteps)
        {
            if (absolute >= divisor)
            {
                var scaled = Amount / divisor;
                return scaled.ToString("0.##", CultureInfo.InvariantCulture) + suffix;
            }
        }

        return Amount.ToString("0.##", CultureInfo.InvariantCulture);
    }

    /// <summary>
    /// 解析用户输入或游戏剪贴板里的金额文本：允许千分位逗号、ISK 后缀、K/M/B/T 缩写。
    /// </summary>
    public static bool TryParse(string? text, out Isk value)
    {
        value = Zero;
        if (string.IsNullOrWhiteSpace(text))
        {
            return false;
        }

        var work = text.Trim().Replace(",", string.Empty, StringComparison.Ordinal).Replace(" ", string.Empty, StringComparison.Ordinal);

        if (work.EndsWith("isk", StringComparison.OrdinalIgnoreCase))
        {
            work = work[..^3];
        }

        var multiplier = 1m;
        if (work.Length > 0)
        {
            switch (char.ToUpperInvariant(work[^1]))
            {
                case 'K':
                    multiplier = 1_000m;
                    work = work[..^1];
                    break;
                case 'M':
                    multiplier = 1_000_000m;
                    work = work[..^1];
                    break;
                case 'B':
                    multiplier = 1_000_000_000m;
                    work = work[..^1];
                    break;
                case 'T':
                    multiplier = 1_000_000_000_000m;
                    work = work[..^1];
                    break;
                default:
                    break;
            }
        }

        const NumberStyles styles = NumberStyles.AllowDecimalPoint | NumberStyles.AllowLeadingSign;
        if (!decimal.TryParse(work, styles, CultureInfo.InvariantCulture, out var amount))
        {
            return false;
        }

        value = new Isk(amount * multiplier);
        return true;
    }

    public override string ToString() => ToExactString();

    public string ToString(string? format, IFormatProvider? formatProvider)
        => format switch
        {
            null or "" => ToExactString(),
            "C" => ToCompactString(),
            _ => Amount.ToString(format, formatProvider ?? CultureInfo.InvariantCulture),
        };
}
