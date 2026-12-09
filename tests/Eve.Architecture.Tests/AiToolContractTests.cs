using System.Text.RegularExpressions;
using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>Guards on the AI tool layer.</summary>
/// <remarks>
/// <para>
/// These tools are the model's only window into local data. A tool that silently
/// disappears, loses its handler, or ships a broken schema makes the model answer
/// confidently from nothing -- the failure the user cannot see.
/// </para>
/// <para>
/// Source-level rather than reflection-based because this project deliberately does
/// not reference Infrastructure from the architecture test assembly. Each rule asserts
/// it scanned a non-zero number of files: a wrong path would otherwise leave the test
/// permanently green, which is worse than having no test.
/// </para>
/// </remarks>
public class AiToolContractTests
{
    /// <summary>Matches a quoted tool name such as "market.price".</summary>
    private static readonly Regex ToolName = new(
        """["](?<name>[a-z]+[.][a-z_]+)["]\s*,?\s*"[^"]*[\u4e00-\u9fa5]""",
        RegexOptions.Compiled);

    /// <summary>Matches a required-parameter list.</summary>
    private static readonly Regex RequiredList = new(
        "new JsonArray[(](?<items>[^)]*)[)]",
        RegexOptions.Compiled);

    private static readonly Lazy<string> RepositoryRoot = new(FindRepositoryRoot);

    private static string FindRepositoryRoot()
    {
        var current = new DirectoryInfo(AppContext.BaseDirectory);
        while (current is not null)
        {
            if (Directory.Exists(Path.Combine(current.FullName, "src"))
                && File.Exists(Path.Combine(current.FullName, "EveMerchant.sln")))
            {
                return current.FullName;
            }

            current = current.Parent;
        }

        throw new InvalidOperationException("找不到仓库根目录");
    }

    private static IEnumerable<string> ToolSourceFiles()
        => Directory.GetFiles(
            Path.Combine(RepositoryRoot.Value, "src", "Eve.Infrastructure", "Ai", "Tools", "Sources"),
            "*.cs");

    /// <summary>Every tool name must be followed by a handler lambda.</summary>
    [Fact]
    public void Every_tool_spec_declares_a_handler()
    {
        var scanned = 0;
        var offenders = new List<string>();

        foreach (var file in ToolSourceFiles())
        {
            scanned++;
            var text = File.ReadAllText(file);

            var matches = ToolName.Matches(text);

            for (var index = 0; index < matches.Count; index++)
            {
                var name = matches[index].Groups["name"].Value;

                // Bound the window at the NEXT tool name, not a fixed character count: a
                // fixed window overlapped into the neighbouring spec, so deleting one
                // tool's handler still found the next one's and the test stayed green.
                var start = matches[index].Index;
                var end = index + 1 < matches.Count ? matches[index + 1].Index : text.Length;
                var window = text[start..end];

                // The handler is one of the spec arguments; these are the stable shapes.
                if (!window.Contains("args =>", StringComparison.Ordinal)
                    && !window.Contains("_ => ", StringComparison.Ordinal))
                {
                    offenders.Add(Path.GetFileName(file) + ": " + name + " 没有 handler");
                }
            }
        }

        Assert.True(scanned > 0, "没有扫到任何工具源文件");
        Assert.Empty(offenders);
    }

    /// <summary>Required parameters must also appear in properties.</summary>
    [Fact]
    public void Required_parameters_are_declared_as_properties()
    {
        var scanned = 0;
        var offenders = new List<string>();

        foreach (var file in ToolSourceFiles())
        {
            scanned++;
            var text = File.ReadAllText(file);

            foreach (Match required in RequiredList.Matches(text))
            {
                // Only inspect lists that sit inside a properties schema.
                if (!text[..required.Index].EndsWith("required\"] = ", StringComparison.Ordinal))
                {
                    continue;
                }

                foreach (Match item in ToolName.Matches(required.Groups["items"].Value))
                {
                    var parameter = item.Groups["name"].Value;
                    var declared = text.Contains(
                        "[\"" + parameter + "\"] = new JsonObject",
                        StringComparison.Ordinal);

                    if (!declared)
                    {
                        offenders.Add(Path.GetFileName(file) + ": 必填参数 " + parameter + " 未声明");
                    }
                }
            }
        }

        Assert.True(scanned > 0, "没有扫到任何工具源文件");
        Assert.Empty(offenders);
    }

    /// <summary>Tool names must be unique, and the set must not silently shrink.</summary>
    [Fact]
    public void Tool_names_are_unique_and_the_count_is_stable()
    {
        var scanned = 0;
        var seen = new Dictionary<string, string>(StringComparer.Ordinal);
        var duplicates = new List<string>();

        foreach (var file in ToolSourceFiles())
        {
            scanned++;
            var text = File.ReadAllText(file);

            foreach (Match match in ToolName.Matches(text))
            {
                var name = match.Groups["name"].Value;
                var origin = Path.GetFileName(file);


                if (seen.TryGetValue(name, out var existing))
                {
                    duplicates.Add(name + "：" + existing + " 与 " + origin);
                }
                else
                {
                    seen[name] = origin;
                }
            }
        }

        Assert.True(scanned > 0, "没有扫到任何工具源文件");
        Assert.Empty(duplicates);

        // A registry that lost half its tools would pass the checks above while being
        // useless, so pin the floor at the current tool count.
        var toolNames = seen.Keys.Where(k => k.Contains('.', StringComparison.Ordinal)).ToList();
        Assert.True(toolNames.Count >= 17, $"工具数量异常减少：{toolNames.Count}");
    }
}