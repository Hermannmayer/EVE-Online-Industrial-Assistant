using System.Text.RegularExpressions;
using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>Guards on the dependency-injection registrations.</summary>
/// <remarks>
/// <para>
/// A plan-edit command was once registered without its <c>IPlanRecalcQuery</c>
/// dependency. Compilation succeeded and every test passed, yet the application crashed
/// at startup: <c>ValidateOnBuild</c> only runs when the container is constructed, which
/// unit tests never do.
/// </para>
/// <para>
/// This walks the constructor of every registered Infrastructure service and asserts each
/// dependency is registered too. It is source-level because the architecture test project
/// deliberately does not reference Infrastructure.
/// </para>
/// </remarks>
public class DiRegistrationTests
{
    private static readonly Lazy<string> Root = new(FindRoot);

    private static string FindRoot()
    {
        var current = new DirectoryInfo(AppContext.BaseDirectory);
        while (current is not null)
        {
            if (File.Exists(Path.Combine(current.FullName, "EveMerchant.sln")))
            {
                return current.FullName;
            }

            current = current.Parent;
        }

        throw new InvalidOperationException("找不到仓库根目录");
    }

    [Fact]
    public void Registered_services_have_their_dependencies_registered()
    {
        var composition = Path.Combine(Root.Value, "src", "Eve.Desktop", "Composition", "AppServices.cs");
        var text = File.ReadAllText(composition);

        var registered = new HashSet<string>(StringComparer.Ordinal);
        foreach (Match match in Regex.Matches(text, @"AddSingleton<([^>]+)>"))
        {
            foreach (var part in match.Groups[1].Value.Split(','))
            {
                registered.Add(Simplify(part));
            }
        }

        Assert.True(registered.Count > 20, $"注册表解析异常，只读到 {registered.Count} 项");

        // Types the container supplies itself, or that a factory lambda passes in.
        var supplied = new HashSet<string>(StringComparer.Ordinal)
        {
            "IServiceProvider", "ILogger", "ILoggerFactory", "ILogger`1", "HttpClient",
            "TimeProvider", "EveDatabase", "EveDatabasePaths", "AppPaths", "IConfiguration",
            "string", "int", "long", "bool", "double", "CancellationToken", "Action", "Func",
            "IReadOnlyList", "IReadOnlyDictionary", "IEnumerable", "IProgress",
        };

        var files = Directory.GetFiles(
            Path.Combine(Root.Value, "src", "Eve.Infrastructure"), "*.cs", SearchOption.AllDirectories);

        var scanned = 0;
        var offenders = new List<string>();
        foreach (var file in files)
        {
            var source = File.ReadAllText(file);

            // The class name must come from the declaration, not the file name: files hold
            // several types and names do not always match.

            foreach (Match declaration in Regex.Matches(source, @"public (?:sealed |abstract |static |partial )*class (?<name>\w+)"))
            {
                var className = declaration.Groups["name"].Value;
                if (!registered.Contains(className))
                {
                    continue;
                }

                var constructor = FindConstructor(source, className);
                if (constructor is null)
                {
                    continue;
                }

                scanned++;
                foreach (var parameter in SplitParameters(constructor))
                {
                    var type = ParameterType(parameter);
                    if (type.Length == 0 || supplied.Contains(type) || registered.Contains(type))
                    {
                        continue;
                    }

                    offenders.Add($"{className} 依赖 {type}，但 {type} 没有注册");
                }
            }
        }

        Assert.True(scanned > 0, "没有扫到任何已注册服务的构造函数");
        Assert.Empty(offenders);
    }

    private static string Simplify(string type)
    {
        var name = type.Trim();
        var angle = name.IndexOf('<', StringComparison.Ordinal);
        if (angle >= 0)
        {
            name = name[..angle];
        }

        var lastDot = name.LastIndexOf('.', StringComparison.Ordinal);
        return lastDot >= 0 ? name[(lastDot + 1)..] : name;
    }

    /// <summary>Extract the parameter list of a type's public constructor.</summary>
    private static string? FindConstructor(string source, string className)
    {
        var marker = $"public {className}(";
        var index = source.IndexOf(marker, StringComparison.Ordinal);
        if (index < 0)
        {
            return null;
        }

        var start = index + marker.Length;
        var depth = 1;
        for (var i = start; i < source.Length; i++)
        {
            depth += source[i] switch { '(' => 1, ')' => -1, _ => 0 };
            if (depth == 0)
            {
                return source[start..i];
            }
        }

        return null;
    }

    /// <summary>Split on commas that are not inside angle brackets or parentheses.</summary>
    private static List<string> SplitParameters(string arguments)
    {
        var result = new List<string>();
        var depth = 0;
        var current = new System.Text.StringBuilder();
        foreach (var character in arguments)
        {
            depth += character switch { '<' or '(' or '[' => 1, '>' or ')' or ']' => -1, _ => 0 };
            if (character == ',' && depth == 0)
            {
                result.Add(current.ToString());
                current.Clear();
                continue;
            }

            current.Append(character);
        }

        if (current.Length > 0)
        {
            result.Add(current.ToString());
        }

        return result;
    }

    /// <summary>Type name of one parameter declaration, or empty when unparseable.</summary>
    private static string ParameterType(string parameter)
    {
        var text = parameter.Trim();

        // Drop a default value; an optional dependency may legitimately be absent.
        var equals = text.Contains('=', StringComparison.Ordinal) ? 1 : -1;
        if (equals >= 0)
        {
            return string.Empty;
        }

        var space = text.LastIndexOf(' ', StringComparison.Ordinal);
        if (space <= 0)
        {
            return string.Empty;
        }

        return Simplify(text[..space].TrimEnd('?').Trim());
    }
}