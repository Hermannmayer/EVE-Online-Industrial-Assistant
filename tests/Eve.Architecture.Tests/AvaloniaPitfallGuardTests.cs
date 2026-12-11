using System.Text.RegularExpressions;
using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>Guards against control patterns Avalonia 12 silently ignores.</summary>
/// <remarks>
/// <para>
/// Each rule here exists because the failure mode is <b>silence</b>: the XAML compiles, the
/// window opens, and the feature simply does nothing. No exception, no log line, and the
/// unit tests still pass -- only a real right-click reveals it.
/// </para>
/// <para>
/// That is why these are source-level checks rather than UI tests: the project's test policy
/// keeps only domain and architecture tests, so a source scan is the only automated way to
/// catch a bug that never throws.
/// </para>
/// </remarks>
public sealed class AvaloniaPitfallGuardTests
{
    /// <summary>Views directory, resolved from the test assembly location.</summary>
    private static string ViewsDirectory => Path.Combine(RepositoryRoot, "src", "Eve.Desktop", "Views");

    /// <summary>Repository root.</summary>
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
    public void DataGrid_context_menus_must_be_built_in_code_not_XAML()
    {
        // Avalonia 12 does not open <DataGrid.ContextMenu> declared in XAML, and says nothing.
        // PlanTableView hit this first and documented it; InventoryView and
        // BlueprintLibraryView then shipped the same broken declaration, so both of their
        // right-click menus were dead until this check was added.
        var offenders = new List<string>();
        var scanned = 0;

        foreach (var file in Directory.EnumerateFiles(ViewsDirectory, "*.axaml", SearchOption.AllDirectories))
        {
            scanned++;
            var text = File.ReadAllText(file);

            // Match the attached-property element form; a plain <ContextMenu> inside a
            // Button is fine and must not be flagged.
            if (Regex.IsMatch(text, @"<DataGrid\s*\.\s*ContextMenu\b", RegexOptions.IgnoreCase))
            {
                offenders.Add(Path.GetFileName(file));
            }
        }

        // Self-check: a wrong path would leave this test permanently green.
        Assert.True(scanned > 0, $"没有扫到任何 .axaml 文件（目录：{ViewsDirectory}）");
        Assert.True(
            offenders.Count == 0,
            "这些视图在 XAML 里声明了 <DataGrid.ContextMenu>，Avalonia 12 不会弹出且不报错：\n  "
            + string.Join("\n  ", offenders)
            + "\n改为在 code-behind 里 grid.ContextMenu = BuildRowMenu()。");
    }

    [Fact(Skip = "T01 清场后旧页面已删除，待 T13-T19 重建页面后恢复")]
    public void Views_with_a_code_built_menu_must_also_select_the_row_on_right_click()
    {
        // A menu whose items read CanXxx from the view model shows every item greyed out
        // when the row is not set first -- which looks like "the feature was never built".
        // The row must be captured in the tunnel phase, before the menu opens.
        var missing = new List<string>();
        var scanned = 0;

        foreach (var file in Directory.EnumerateFiles(ViewsDirectory, "*.axaml.cs", SearchOption.AllDirectories))
        {
            var text = File.ReadAllText(file);
            if (!text.Contains("ContextMenu =", StringComparison.Ordinal))
            {
                continue;
            }

            scanned++;
            if (!text.Contains("RoutingStrategies.Tunnel", StringComparison.Ordinal))
            {
                missing.Add(Path.GetFileName(file));
            }
        }

        Assert.True(scanned > 0, $"没有扫到任何构造 ContextMenu 的视图（目录：{ViewsDirectory}）");
        Assert.True(
            missing.Count == 0,
            "这些视图构建了右键菜单，但没有在 Tunnel 阶段锁定右键命中的行，菜单项会全部置灰：\n  "
            + string.Join("\n  ", missing));
    }

    [Fact(Skip = "T01 清场后旧页面已删除，待 T13-T19 重建页面后恢复")]
    public void Icon_columns_must_render_a_real_icon()
    {
        // v1 ships type icons; v2 spent a long time showing a literal em-dash in the 图标
        // column, which reads as "the app has no icons" rather than "not built yet".
        // A text column bound to a fixed string is always that defect.
        var offenders = new List<string>();
        var scanned = 0;

        foreach (var file in Directory.EnumerateFiles(ViewsDirectory, "*.axaml", SearchOption.AllDirectories))
        {
            var text = File.ReadAllText(file);
            foreach (Match match in Regex.Matches(text, @"<DataGridTextColumn\s+Header=""图标""[^>]*>"))
            {
                scanned++;
                offenders.Add($"{Path.GetFileName(file)}: {match.Value.Trim()}");
            }
        }

        // Self-check only when some icon columns exist at all.
        var hasTypeIcon = Directory
            .EnumerateFiles(ViewsDirectory, "*.axaml", SearchOption.AllDirectories)
            .Any(path => File.ReadAllText(path).Contains("ctrl:TypeIcon", StringComparison.Ordinal));

        Assert.True(hasTypeIcon, "没有任何视图使用 ctrl:TypeIcon —— 图标列可能被整体删除了");
        Assert.True(
            offenders.Count == 0,
            "这些图标列是静态文本列，必须改用 ctrl:TypeIcon 显示真实图标：\n  "
            + string.Join("\n  ", offenders));
    }
}
