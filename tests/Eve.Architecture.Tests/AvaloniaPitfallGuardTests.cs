using System.Reflection;
using System.Text.RegularExpressions;
using System.Xml.Linq;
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

    /// <summary>Desktop root directory, covering both Views and Dialogs.</summary>
    private static string DesktopDirectory => Path.Combine(RepositoryRoot, "src", "Eve.Desktop");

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

    [Fact]
    public void ExtendClientArea_windows_must_disable_system_chrome()
    {
        var offenders = new List<string>();
        var customChromeWindows = 0;

        foreach (var file in Directory.EnumerateFiles(DesktopDirectory, "*.axaml", SearchOption.AllDirectories))
        {
            var text = File.ReadAllText(file);
            if (text.Contains("WindowDecorations=\"BorderOnly\"", StringComparison.Ordinal)
                || text.Contains("WindowDecorations=\"None\"", StringComparison.Ordinal))
            {
                customChromeWindows++;
            }

            if (text.Contains("ExtendClientAreaToDecorationsHint=\"True\"", StringComparison.Ordinal)
                && !text.Contains("WindowDecorations=\"BorderOnly\"", StringComparison.Ordinal)
                && !text.Contains("WindowDecorations=\"None\"", StringComparison.Ordinal))
            {
                offenders.Add(Path.GetRelativePath(DesktopDirectory, file));
            }
        }

        Assert.True(customChromeWindows > 0, "没有扫到任何使用 WindowDecorations=\"BorderOnly\" 或 \"None\" 的自绘标题栏窗口");
        Assert.True(
            offenders.Count == 0,
            "以下窗口开启了 ExtendClientAreaToDecorationsHint=\"True\" 但未通过 WindowDecorations=\"BorderOnly\"/\"None\" 关闭原生标题栏，会导致文字重影与多余全屏按钮：\n  "
            + string.Join("\n  ", offenders));
    }

    [Fact]
    public void Numeric_CommandParameter_must_not_target_int_or_double_RelayCommand()
    {
        var presentationAssembly = typeof(Eve.Presentation.ViewModelBase).Assembly;
        var offenders = new List<string>();

        foreach (var file in Directory.EnumerateFiles(DesktopDirectory, "*.axaml", SearchOption.AllDirectories))
        {
            var doc = XDocument.Load(file);
            var nsMap = BuildClrNamespaceMap(doc.Root);
            ScanNumericCommandParameters(doc.Root, currentDataType: null, nsMap, presentationAssembly, file, offenders);
        }

        Assert.True(
            offenders.Count == 0,
            "以下 XAML 将数字字面量 CommandParameter=\"...\" 传给了强类型 numeric RelayCommand，运行时会抛 ArgumentException 闪退（请改用 string? 参数解析）：\n  "
            + string.Join("\n  ", offenders));
    }

    [Fact]
    public void NumericUpDown_Value_bindings_must_bind_to_decimal_properties()
    {
        var presentationAssembly = typeof(Eve.Presentation.ViewModelBase).Assembly;
        var offenders = new List<string>();
        var scanned = 0;

        foreach (var file in Directory.EnumerateFiles(DesktopDirectory, "*.axaml", SearchOption.AllDirectories))
        {
            var doc = XDocument.Load(file);
            var nsMap = BuildClrNamespaceMap(doc.Root);
            ScanNumericUpDowns(doc.Root, currentDataType: null, nsMap, presentationAssembly, file, offenders, ref scanned);
        }

        Assert.True(scanned > 0, "没有扫到任何 NumericUpDown 绑定");
        Assert.True(
            offenders.Count == 0,
            "以下 NumericUpDown.Value 绑定到非 decimal/decimal? 属性，编译绑定写回时会抛 InvalidCastException 红框报错：\n  "
            + string.Join("\n  ", offenders));
    }

    [Fact]
    public void Code_behind_must_not_reassign_DataContext_in_OnDataContextChanged()
    {
        var offenders = new List<string>();

        foreach (var file in Directory.EnumerateFiles(DesktopDirectory, "*.axaml.cs", SearchOption.AllDirectories))
        {
            var text = File.ReadAllText(file);
            var match = Regex.Match(text, @"protected\s+override\s+void\s+OnDataContextChanged\s*\([^)]*\)\s*\{");
            if (!match.Success)
            {
                continue;
            }

            var body = ExtractBraceBlock(text, match.Index + match.Length - 1);
            if (Regex.IsMatch(body, @"\b(?:this\.)?DataContext\s*="))
            {
                offenders.Add(Path.GetRelativePath(DesktopDirectory, file));
            }
        }

        Assert.True(
            offenders.Count == 0,
            "禁止在 OnDataContextChanged 内覆写 DataContext，请改为由父 ViewModel 持有子 ViewModel 并在父 XAML 显式绑定：\n  "
            + string.Join("\n  ", offenders));
    }

    private static Dictionary<string, string> BuildClrNamespaceMap(XElement? root)
    {
        var map = new Dictionary<string, string>(StringComparer.Ordinal);
        if (root is null)
        {
            return map;
        }

        foreach (var attr in root.Attributes())
        {
            if (attr.IsNamespaceDeclaration && attr.Value.StartsWith("using:", StringComparison.Ordinal))
            {
                map[attr.Name.LocalName] = attr.Value["using:".Length..];
            }
        }

        return map;
    }

    private static Type? ResolveDataType(string? xDataType, Dictionary<string, string> nsMap, Assembly assembly)
    {
        if (string.IsNullOrWhiteSpace(xDataType))
        {
            return null;
        }

        var parts = xDataType.Split(':', 2);
        if (parts.Length != 2 || !nsMap.TryGetValue(parts[0], out var clrNs))
        {
            return null;
        }

        return assembly.GetType($"{clrNs}.{parts[1]}");
    }

    private static void ScanNumericCommandParameters(
        XElement? element,
        Type? currentDataType,
        Dictionary<string, string> nsMap,
        Assembly assembly,
        string file,
        List<string> offenders)
    {
        if (element is null)
        {
            return;
        }

        var xNs = XNamespace.Get("http://schemas.microsoft.com/winfx/2006/xaml");
        var dataTypeAttr = element.Attribute(xNs + "DataType")?.Value;
        var effectiveType = ResolveDataType(dataTypeAttr, nsMap, assembly) ?? currentDataType;

        var cmdAttr = element.Attribute("Command")?.Value;
        var paramAttr = element.Attribute("CommandParameter")?.Value;
        if (effectiveType is not null
            && !string.IsNullOrWhiteSpace(cmdAttr)
            && !string.IsNullOrWhiteSpace(paramAttr)
            && Regex.IsMatch(paramAttr.Trim(), @"^-?\d+(?:\.\d+)?$"))
        {
            var bindingMatch = Regex.Match(cmdAttr, @"\{Binding\s+([A-Za-z0-9_.]+)");
            if (bindingMatch.Success)
            {
                var cmdPath = bindingMatch.Groups[1].Value;
                var cmdName = cmdPath.Split('.').Last();
                if (cmdName.EndsWith("Command", StringComparison.Ordinal))
                {
                    var methodBase = cmdName[..^"Command".Length];
                    var methods = effectiveType.GetMethods(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic)
                        .Where(m => m.Name == methodBase || m.Name == methodBase + "Async");
                    foreach (var m in methods)
                    {
                        var p = m.GetParameters();
                        if (p.Length > 0 && (p[0].ParameterType == typeof(int) || p[0].ParameterType == typeof(long) || p[0].ParameterType == typeof(double)))
                        {
                            offenders.Add($"{Path.GetFileName(file)}: {effectiveType.Name}.{m.Name}({p[0].ParameterType.Name}) <- CommandParameter=\"{paramAttr}\"");
                        }
                    }
                }
            }
        }

        foreach (var child in element.Elements())
        {
            ScanNumericCommandParameters(child, effectiveType, nsMap, assembly, file, offenders);
        }
    }

    private static void ScanNumericUpDowns(
        XElement? element,
        Type? currentDataType,
        Dictionary<string, string> nsMap,
        Assembly assembly,
        string file,
        List<string> offenders,
        ref int scanned)
    {
        if (element is null)
        {
            return;
        }

        var xNs = XNamespace.Get("http://schemas.microsoft.com/winfx/2006/xaml");
        var dataTypeAttr = element.Attribute(xNs + "DataType")?.Value;
        var effectiveType = ResolveDataType(dataTypeAttr, nsMap, assembly) ?? currentDataType;

        if (element.Name.LocalName == "NumericUpDown")
        {
            var valueAttr = element.Attribute("Value")?.Value;
            if (!string.IsNullOrWhiteSpace(valueAttr))
            {
                var bindingMatch = Regex.Match(valueAttr, @"\{Binding\s+([A-Za-z0-9_.]+)");
                if (bindingMatch.Success && effectiveType is not null)
                {
                    var path = bindingMatch.Groups[1].Value;
                    var propType = ResolvePropertyType(effectiveType, path);
                    if (propType is not null)
                    {
                        scanned++;
                        if (propType != typeof(decimal) && propType != typeof(decimal?))
                        {
                            offenders.Add($"{Path.GetFileName(file)}: {effectiveType.Name}.{path} is {propType.Name} (expected decimal/decimal?)");
                        }
                    }
                }
            }
        }

        foreach (var child in element.Elements())
        {
            ScanNumericUpDowns(child, effectiveType, nsMap, assembly, file, offenders, ref scanned);
        }
    }

    private static Type? ResolvePropertyType(Type rootType, string path)
    {
        var current = rootType;
        foreach (var segment in path.Split('.'))
        {
            var prop = current.GetProperty(segment, BindingFlags.Instance | BindingFlags.Public);
            if (prop is null)
            {
                return null;
            }

            current = prop.PropertyType;
        }

        return current;
    }

    private static string ExtractBraceBlock(string text, int openBraceIndex)
    {
        var depth = 0;
        for (var i = openBraceIndex; i < text.Length; i++)
        {
            if (text[i] == '{')
            {
                depth++;
            }
            else if (text[i] == '}')
            {
                depth--;
                if (depth == 0)
                {
                    return text[openBraceIndex..(i + 1)];
                }
            }
        }

        return text[openBraceIndex..];
    }
}
