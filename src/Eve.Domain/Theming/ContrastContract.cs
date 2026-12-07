namespace Eve.Domain.Theming;

/// <summary>
/// WCAG 对比度计算与「配色契约」断言。
/// 契约是纯数据不变量：新增主题会被同一套检查自动覆盖（对齐 v1 `CONTRAST_CONTRACT`）。
/// </summary>
public static class ContrastContract
{
    /// <summary>WCAG 1.4.3 正文最小对比度。</summary>
    public const double MinTextRatio = 4.5;

    /// <summary>WCAG 1.4.11 非文字（图形/图标）最小对比度。</summary>
    public const double MinNonTextRatio = 3.0;

    /// <summary>深色的面层次（由暗到亮）。</summary>
    public static readonly IReadOnlyList<string> SurfaceOrderDark =
        [ThemeTokens.BgDark, ThemeTokens.BgSurface, ThemeTokens.BgSurfaceLight, ThemeTokens.BgHover];

    /// <summary>浅色的面层次（由暗到亮）；与深色次序不同，不能共用一串。</summary>
    public static readonly IReadOnlyList<string> SurfaceOrderLight =
        [ThemeTokens.BgHover, ThemeTokens.BgSurfaceLight, ThemeTokens.BgDark, ThemeTokens.BgSurface];

    /// <summary>配色契约：角色 → (前景 token, 背景 token, 阈值)。改样式必须同步改这张表。</summary>
    public static readonly IReadOnlyList<ContrastRule> Rules =
    [
        new("窗口标题", ThemeTokens.TextBright, ThemeTokens.BgDark, MinTextRatio),
        new("窗口副标题", ThemeTokens.TextSecondary, ThemeTokens.BgDark, MinTextRatio),
        new("导航项文字", ThemeTokens.TextPrimary, ThemeTokens.BgSurface, MinTextRatio),
        new("导航项文字(选中)", ThemeTokens.TextBright, ThemeTokens.BgSurfaceLight, MinTextRatio),
        new("正文", ThemeTokens.TextPrimary, ThemeTokens.BgDark, MinTextRatio),
        new("卡片标题", ThemeTokens.TextBright, ThemeTokens.BgSurface, MinTextRatio),
        new("卡片说明", ThemeTokens.TextSecondary, ThemeTokens.BgSurface, MinTextRatio),
        new("输入框文字", ThemeTokens.TextPrimary, ThemeTokens.BgHover, MinTextRatio),
        new("表格表头文字", ThemeTokens.TextPrimary, ThemeTokens.BgSurface, MinTextRatio),
        new("表格单元格文字", ThemeTokens.TextPrimary, ThemeTokens.BgDark, MinTextRatio),
        new("表格选中行文字", ThemeTokens.TextBright, ThemeTokens.BgSurfaceLight, MinTextRatio),
        new("主色块上的文字", ThemeTokens.TextOnPrimary, ThemeTokens.Primary, MinTextRatio),
        new("分隔线可见", ThemeTokens.Border, ThemeTokens.BgDark, MinNonTextRatio),
        new("强调色图标", ThemeTokens.AccentCyan, ThemeTokens.BgDark, MinNonTextRatio),
    ];

    /// <summary>相对亮度（WCAG 2.x）。</summary>
    public static double RelativeLuminance(string color)
    {
        var (r, g, b) = ToRgb(color);
        return (0.2126 * Channel(r)) + (0.7152 * Channel(g)) + (0.0722 * Channel(b));
    }

    /// <summary>两个 <c>#rrggbb</c> 的对比度，范围 1:1 到 21:1。</summary>
    public static double ContrastRatio(string foreground, string background)
    {
        var a = RelativeLuminance(foreground);
        var b = RelativeLuminance(background);
        var lighter = Math.Max(a, b);
        var darker = Math.Min(a, b);
        return (lighter + 0.05) / (darker + 0.05);
    }

    /// <summary>检查一套色板的全部契约、面层次与键完整性，返回所有违规项（空表示通过）。</summary>
    public static IReadOnlyList<string> Validate(ThemePalette palette)
    {
        ArgumentNullException.ThrowIfNull(palette);

        var violations = new List<string>();

        foreach (var token in ThemeTokens.All)
        {
            if (!palette.Colors.ContainsKey(token))
            {
                violations.Add($"缺少 token：{token}");
            }
        }

        if (!palette.Colors.ContainsKey(ThemeTokens.BgDark))
        {
            return violations;
        }

        foreach (var rule in Rules)
        {
            if (!palette.Colors.ContainsKey(rule.Foreground) || !palette.Colors.ContainsKey(rule.Background))
            {
                continue;
            }

            var ratio = ContrastRatio(palette[rule.Foreground], palette[rule.Background]);
            if (ratio < rule.MinRatio)
            {
                violations.Add($"{rule.Role}：{rule.Foreground}/{rule.Background} 仅 {ratio:F2}:1，要求 ≥ {rule.MinRatio:F1}");
            }
        }

        var order = palette.IsDark ? SurfaceOrderDark : SurfaceOrderLight;
        var luminance = order.Select(token => palette.Colors.TryGetValue(token, out var hex) ? RelativeLuminance(hex) : double.NaN).ToList();
        for (var i = 1; i < luminance.Count; i++)
        {
            if (double.IsNaN(luminance[i]) || double.IsNaN(luminance[i - 1]))
            {
                continue;
            }

            if (luminance[i] <= luminance[i - 1])
            {
                violations.Add($"面层次翻转：{order[i]} 的亮度未高于 {order[i - 1]}");
            }
        }

        return violations;
    }

    private static (int R, int G, int B) ToRgb(string color)
    {
        var text = color.Trim().TrimStart('#');
        if (text.Length == 3)
        {
            text = string.Concat(text.Select(ch => new string(ch, 2)));
        }

        if (text.Length != 6 || !int.TryParse(text, System.Globalization.NumberStyles.HexNumber, System.Globalization.CultureInfo.InvariantCulture, out var value))
        {
            throw new ArgumentException($"不是 #rrggbb 颜色：{color}", nameof(color));
        }

        return ((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF);
    }

    private static double Channel(int value)
    {
        var c = value / 255.0;
        return c <= 0.03928 ? c / 12.92 : Math.Pow((c + 0.055) / 1.055, 2.4);
    }
}

/// <summary>一条配色契约。</summary>
public sealed record ContrastRule(string Role, string Foreground, string Background, double MinRatio);
