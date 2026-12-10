using System.Text.RegularExpressions;
using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>Keeps the top-level navigation identical to v1's seven pages.</summary>
/// <remarks>
/// <para>
/// v1's <c>ui_qml/constants.py :: NAV_TREE</c> has exactly seven entries. v2 drifted to
/// fourteen by promoting things v1 reaches from a parent page -- the cart, the blueprint
/// library, assets, the movers board, the chain view -- to top-level entries.
/// </para>
/// <para>
/// That drift is easy to reintroduce one page at a time, and each step looks harmless in
/// isolation. Hence a source-level check rather than a review guideline.
/// </para>
/// </remarks>
public sealed class NavigationGuardTests
{
    /// <summary>Keys v1 uses, in v1's order.</summary>
    private static readonly string[] ExpectedKeys =
        ["query", "estimate", "industry", "trade", "watchlist", "contract", "storage"];

    private static string NavigationSourcePath => Path.Combine(
        RepositoryRoot, "src", "Eve.Desktop", "Composition", "Navigation.cs");

    private static string RepositoryRoot
    {
        get
        {
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "EveMerchant.sln")))
            {
                dir = dir.Parent;
            }

            Assert.NotNull(dir);
            return dir!.FullName;
        }
    }

    [Fact]
    public void Top_level_navigation_has_exactly_seven_entries()
    {
        var keys = ReadNavigationKeys();

        Assert.True(
            keys.Count == 7,
            $"顶层导航应为 7 项（v1 NAV_TREE），实际 {keys.Count} 项：{string.Join(", ", keys)}");
    }

    [Fact]
    public void Top_level_navigation_uses_v1_keys_in_v1_order()
    {
        var keys = ReadNavigationKeys();

        Assert.Equal(ExpectedKeys, keys);
    }

    [Fact]
    public void Ai_assistant_and_settings_are_not_navigation_entries()
    {
        // v1 puts both on the shell: the assistant is an overlay so you keep your context,
        // and settings are one of the three bottom icons. A navigation entry for either
        // navigates <i>away</i> from what the user was reading.
        var keys = ReadNavigationKeys();

        Assert.DoesNotContain("chat", keys);
        Assert.DoesNotContain("settings", keys);
    }

    /// <summary>Read the page keys passed to <c>new NavigationItem</c>.</summary>
    /// <returns>Keys in source order.</returns>
    private static List<string> ReadNavigationKeys()
    {
        Assert.True(File.Exists(NavigationSourcePath), $"找不到 {NavigationSourcePath}");
        var text = File.ReadAllText(NavigationSourcePath);

        // Each entry starts with new NavigationItem( followed by the quoted key on its own line.
        var matches = Regex.Matches(
            text,
            @"new\s+NavigationItem\(\s*\r?\n\s*\""(?<key>[a-z-]+)\""");

        var keys = matches.Select(m => m.Groups["key"].Value).ToList();

        // Self-check: a broken pattern would make every assertion above vacuously pass.
        Assert.True(keys.Count > 0, "没有解析到任何导航 key —— 正则或文件结构变了");
        return keys;
    }
}