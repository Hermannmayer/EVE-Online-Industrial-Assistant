using Eve.Domain.Theming;

namespace Eve.Infrastructure.Theming;

/// <summary>
/// 主题注册表：全应用唯一色值来源。视图层只许引用 token 名，不得再写十六进制（对齐 v1 单一 token 源）。
/// 当前色板为占位实现，色值可整体替换而不动任何视图。
/// </summary>
public sealed class ThemeRegistry
{
    public const string DefaultThemeId = "eve-night";

    private readonly Dictionary<string, ThemePalette> _palettes;

    public ThemeRegistry()
    {
        _palettes = new Dictionary<string, ThemePalette>(StringComparer.Ordinal)
        {
            ["eve-night"] = new ThemePalette("eve-night", "EVE 夜航（深色）", "dark", 10, EveNightColors),
            ["eve-daylight"] = new ThemePalette("eve-daylight", "EVE 白昼（浅色）", "light", 10, EveDaylightColors),
        };

        Themes = _palettes.Values.ToList();
    }

    public IReadOnlyList<ThemePalette> Themes { get; }

    /// <summary>按 id 取色板；未知 id 退回默认色板，便于老配置兜底。</summary>
    public ThemePalette Resolve(string? themeId)
        => themeId is not null && _palettes.TryGetValue(themeId, out var palette) ? palette : _palettes[DefaultThemeId];

    /// <summary>深色占位色板。全部色值可替换，替换后必须重跑 ContrastContract.Validate。</summary>
    private static readonly IReadOnlyDictionary<string, string> EveNightColors = new Dictionary<string, string>(StringComparer.Ordinal)
    {
        [ThemeTokens.BgDark] = "#0a0e13",
        [ThemeTokens.BgSurface] = "#11171f",
        [ThemeTokens.BgSurfaceLight] = "#16202b",
        [ThemeTokens.BgHover] = "#1d2733",
        [ThemeTokens.Primary] = "#35c7d8",
        [ThemeTokens.AccentRed] = "#e2686e",
        [ThemeTokens.AccentGreen] = "#4fc98a",
        [ThemeTokens.AccentYellow] = "#e8b54b",
        [ThemeTokens.AccentOrange] = "#e8954b",
        [ThemeTokens.AccentPurple] = "#a98ce8",
        [ThemeTokens.AccentCyan] = "#35c7d8",
        [ThemeTokens.TextPrimary] = "#e6edf5",
        [ThemeTokens.TextBright] = "#ffffff",
        [ThemeTokens.TextSecondary] = "#a3b1c2",
        [ThemeTokens.TextOnPrimary] = "#0a0e13",
        [ThemeTokens.Border] = "#3d4b5a",
    };

    /// <summary>浅色占位色板。</summary>
    private static readonly IReadOnlyDictionary<string, string> EveDaylightColors = new Dictionary<string, string>(StringComparer.Ordinal)
    {
        [ThemeTokens.BgDark] = "#f4f6f9",
        [ThemeTokens.BgSurface] = "#ffffff",
        [ThemeTokens.BgSurfaceLight] = "#e8eef5",
        [ThemeTokens.BgHover] = "#dbe4ee",
        [ThemeTokens.Primary] = "#0e7c8c",
        [ThemeTokens.AccentRed] = "#b3261e",
        [ThemeTokens.AccentGreen] = "#1e7a4d",
        [ThemeTokens.AccentYellow] = "#8a5a00",
        [ThemeTokens.AccentOrange] = "#a34f00",
        [ThemeTokens.AccentPurple] = "#5b3fa8",
        [ThemeTokens.AccentCyan] = "#0e7c8c",
        [ThemeTokens.TextPrimary] = "#1a2129",
        [ThemeTokens.TextBright] = "#000000",
        [ThemeTokens.TextSecondary] = "#4d5a68",
        [ThemeTokens.TextOnPrimary] = "#ffffff",
        [ThemeTokens.Border] = "#8d9aa8",
    };
}
