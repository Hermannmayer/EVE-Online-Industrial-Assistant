namespace Eve.Domain.Theming;

/// <summary>
/// 主题色板与 token 名。色值只作为领域数据存在，画由视图层负责（对齐 v1 `domain/theme_contrast.py` 的分工）。
/// </summary>
public static class ThemeTokens
{
    public const string BgDark = "BG_DARK";
    public const string BgSurface = "BG_SURFACE";
    public const string BgSurfaceLight = "BG_SURFACE_LIGHT";
    public const string BgHover = "BG_HOVER";
    public const string Primary = "PRIMARY";
    public const string AccentRed = "ACCENT_RED";
    public const string AccentGreen = "ACCENT_GREEN";
    public const string AccentYellow = "ACCENT_YELLOW";
    public const string AccentOrange = "ACCENT_ORANGE";
    public const string AccentPurple = "ACCENT_PURPLE";
    public const string AccentCyan = "ACCENT_CYAN";
    public const string TextPrimary = "TEXT_PRIMARY";
    public const string TextBright = "TEXT_BRIGHT";
    public const string TextSecondary = "TEXT_SECONDARY";
    public const string TextOnPrimary = "TEXT_ON_PRIMARY";
    public const string Border = "BORDER";

    /// <summary>每套色板必须提供的全部键；新增键须同步改这里与两套色板。</summary>
    public static readonly IReadOnlyList<string> All =
    [
        BgDark, BgSurface, BgSurfaceLight, BgHover,
        Primary, AccentRed, AccentGreen, AccentYellow, AccentOrange, AccentPurple, AccentCyan,
        TextPrimary, TextBright, TextSecondary, TextOnPrimary, Border,
    ];
}

/// <summary>一套主题色板。Mode 取 <c>dark</c> 或 <c>light</c>。</summary>
public sealed record ThemePalette(string Id, string Name, string Mode, int Radius, IReadOnlyDictionary<string, string> Colors)
{
    /// <summary>是否为深色主题。</summary>
    public bool IsDark => string.Equals(Mode, "dark", StringComparison.Ordinal);

    /// <summary>按 token 名取 <c>#rrggbb</c>；缺失直接抛出，不做静默回退。</summary>
    public string this[string token] =>
        Colors.TryGetValue(token, out var value)
            ? value
            : throw new KeyNotFoundException($"色板 {Id} 缺少 token: {token}");
}
