using System.Globalization;
using System.Text;
using Eve.Domain.Theming;

namespace Eve.Infrastructure.Theming;

/// <summary>
/// 把色板导出成 Avalonia 资源字典文本。产物是构建生成物，视图与代码都不手写色值（对齐 v1 单一 token 源）。
/// </summary>
public static class ThemePaletteWriter
{
    /// <summary>
    /// 生成一份含深/浅两个 <c>ThemeDictionaries</c> 分支的资源字典 XAML。
    /// </summary>
    /// <param name="themes">按顺序输出；第一个深色主题与第一个浅色主题分别作为 Dark、Light 分支。</param>
    /// <returns>可直接写入 <c>.axaml</c> 的文本。</returns>
    /// <remarks>只做字符串拼接，不读写文件。</remarks>
    public static string WriteResourceDictionary(IReadOnlyList<ThemePalette> themes)
    {
        ArgumentNullException.ThrowIfNull(themes);
        if (themes.Count == 0)
        {
            throw new ArgumentException("至少需要一个主题", nameof(themes));
        }

        var dark = themes.FirstOrDefault(t => t.IsDark) ?? themes[0];
        var light = themes.FirstOrDefault(t => !t.IsDark) ?? dark;

        var builder = new StringBuilder();
        builder.AppendLine("<ResourceDictionary xmlns=\"https://github.com/avaloniaui\"");
        builder.AppendLine("                    xmlns:x=\"http://schemas.microsoft.com/winfx/2006/xaml\">");
        builder.AppendLine();
        builder.AppendLine("  <!-- 由 Eve.Infrastructure.Theming.ThemePaletteWriter 生成；请勿手改，改色请改 ThemeRegistry。 -->");
        builder.AppendLine("  <ResourceDictionary.ThemeDictionaries>");
        AppendVariant(builder, "Dark", dark);
        AppendVariant(builder, "Light", light);
        builder.AppendLine("  </ResourceDictionary.ThemeDictionaries>");
        builder.AppendLine();
        builder.AppendLine("</ResourceDictionary>");
        return builder.ToString();
    }

    /// <summary>把 token 名转成资源键：<c>BG_DARK</c> → <c>EveBgDark</c>。</summary>
    public static string ResourceKey(string token)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(token);

        var builder = new StringBuilder("Eve");
        var upperNext = true;
        foreach (var ch in token)
        {
            if (ch == '_')
            {
                upperNext = true;
                continue;
            }

            builder.Append(upperNext ? char.ToUpperInvariant(ch) : char.ToLowerInvariant(ch));
            upperNext = false;
        }

        return builder.ToString();
    }

    private static void AppendVariant(StringBuilder builder, string variant, ThemePalette palette)
    {
        builder.AppendLine(CultureInfo.InvariantCulture, $"    <ResourceDictionary x:Key=\"{variant}\">");

        foreach (var token in ThemeTokens.All)
        {
            if (!palette.Colors.TryGetValue(token, out var hex))
            {
                continue;
            }

            builder.AppendLine(CultureInfo.InvariantCulture, $"      <SolidColorBrush x:Key=\"{ResourceKey(token)}\" Color=\"{hex}\" />");
        }

        builder.AppendLine("    </ResourceDictionary>");
    }
}
