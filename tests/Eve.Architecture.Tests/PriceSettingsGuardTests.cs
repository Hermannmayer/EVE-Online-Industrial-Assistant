using System.Text.RegularExpressions;
using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>Guards the user's price settings against being bypassed.</summary>
/// <remarks>
/// <para>
/// Price source used to be hardcoded (<c>PriceSettings.Default</c>) at every call site, so
/// the setting existed in the type system but could not be reached by a user. The failure
/// was invisible: the numbers looked reasonable, they were just always Jita sell price.
/// </para>
/// <para>
/// The dangerous part is when some call sites honour the setting and others do not --
/// the blueprint page and the AI assistant would then quote different numbers for the
/// same blueprint, which reads as "this program's maths cannot be trusted".
/// </para>
/// </remarks>
public sealed class PriceSettingsGuardTests
{
    private static string SourceRoot => Path.Combine(RepositoryRoot, "src");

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
    public void Default_price_settings_are_never_passed_directly_to_a_query()
    {
        // Allowed: the definition itself, and `?? PriceSettings.Default` fallbacks for a
        // missing settings store. Anything else means a call site ignores the user's choice.
        var offenders = new List<string>();
        var scanned = 0;

        foreach (var file in Directory.EnumerateFiles(SourceRoot, "*.cs", SearchOption.AllDirectories))
        {
            // Skip build output; it contains generated copies of the same sources.
            if (file.Contains($"{Path.DirectorySeparatorChar}obj{Path.DirectorySeparatorChar}", StringComparison.Ordinal)
                || file.Contains($"{Path.DirectorySeparatorChar}bin{Path.DirectorySeparatorChar}", StringComparison.Ordinal))
            {
                continue;
            }

            scanned++;
            var lines = File.ReadAllLines(file);
            for (var i = 0; i < lines.Length; i++)
            {
                var line = lines[i];
                if (!line.Contains("PriceSettings.Default", StringComparison.Ordinal))
                {
                    continue;
                }

                // The declaration of the default value itself.
                if (Regex.IsMatch(line, @"public\s+static\s+PriceSettings\s+Default"))
                {
                    continue;
                }

                // `?? PriceSettings.Default` / `PriceSettings.Default;` after a null fallback
                // on the same or the previous line.
                var previous = i > 0 ? lines[i - 1] : string.Empty;
                if (line.Contains("??", StringComparison.Ordinal)
                    || previous.TrimEnd().EndsWith("??", StringComparison.Ordinal))
                {
                    continue;
                }

                offenders.Add($"{Path.GetRelativePath(SourceRoot, file)}:{i + 1}  {line.Trim()}");
            }
        }

        Assert.True(scanned > 0, $"没有扫到任何源文件（目录：{SourceRoot}）");
        Assert.True(
            offenders.Count == 0,
            "这些地方直接用了默认价格设置，用户的取价来源会被忽略：\n  "
            + string.Join("\n  ", offenders));
    }

    [Fact]
    public void Queries_do_not_hardcode_the_npc_facility_tax()
    {
        // FacilityTaxNpc is 0.25%, correct only for an NPC station. A structure user's costs
        // and plan profits were all wrong while the queries kept that constant.
        // Allowed: the constant's declaration, and the documented fallback in the hangar
        // service when a hangar has no configuration.
        var offenders = new List<string>();
        var scanned = 0;

        foreach (var file in Directory.EnumerateFiles(SourceRoot, "*.cs", SearchOption.AllDirectories))
        {
            if (file.Contains($"{Path.DirectorySeparatorChar}obj{Path.DirectorySeparatorChar}", StringComparison.Ordinal)
                || file.Contains($"{Path.DirectorySeparatorChar}bin{Path.DirectorySeparatorChar}", StringComparison.Ordinal))
            {
                continue;
            }

            var lines = File.ReadAllLines(file);
            for (var i = 0; i < lines.Length; i++)
            {
                var line = lines[i];
                if (!line.Contains("FacilityTaxNpc", StringComparison.Ordinal))
                {
                    continue;
                }

                // Prose explaining the rule is not a violation -- the check is about code.
                var trimmed = line.TrimStart();
                if (trimmed.StartsWith("//", StringComparison.Ordinal)
                    || trimmed.StartsWith("///", StringComparison.Ordinal)
                    || trimmed.StartsWith('*', StringComparison.Ordinal))
                {
                    continue;
                }

                scanned++;

                // Declaration of the constant itself.
                if (Regex.IsMatch(line, @"const\s+double\s+FacilityTaxNpc"))
                {
                    continue;
                }

                // Default parameter values on the pure domain functions: those are the
                // documented fallback when a caller does not supply multipliers.
                if (Regex.IsMatch(line, @"double\s+facilityTax\s*=|double\s+FacilityTax\s*="))
                {
                    continue;
                }

                // The hangar service's own fallback for an unconfigured hangar.
                if (file.EndsWith("SqliteHangarConfigService.cs", StringComparison.Ordinal))
                {
                    continue;
                }

                offenders.Add($"{Path.GetRelativePath(SourceRoot, file)}:{i + 1}  {line.Trim()}");
            }
        }

        Assert.True(scanned > 0, $"没有扫到任何 FacilityTaxNpc 引用（目录：{SourceRoot}）");
        Assert.True(
            offenders.Count == 0,
            "这些地方把 NPC 税率当固定值用，建筑用户的成本会算错：\n  "
            + string.Join("\n  ", offenders));
    }

    [Fact]
    public void Plan_totals_take_the_structure_material_saving_from_the_hangar()
    {
        // StructureMaterialSaving used to be the literal 1.0, meaning "no structure".
        // A user building in a Raitaru/Azbel/Sotiyo therefore saw every material cost
        // one percent too high -- and one percent of a billion isk is not noise.
        var offenders = new List<string>();
        var scanned = 0;

        foreach (var file in Directory.EnumerateFiles(SourceRoot, "*.cs", SearchOption.AllDirectories))
        {
            if (file.Contains($"{Path.DirectorySeparatorChar}obj{Path.DirectorySeparatorChar}", StringComparison.Ordinal)
                || file.Contains($"{Path.DirectorySeparatorChar}bin{Path.DirectorySeparatorChar}", StringComparison.Ordinal))
            {
                continue;
            }

            scanned++;
            var lines = File.ReadAllLines(file);
            for (var i = 0; i < lines.Length; i++)
            {
                var trimmed = lines[i].TrimStart();
                if (trimmed.StartsWith("//", StringComparison.Ordinal))
                {
                    continue;
                }

                if (Regex.IsMatch(lines[i], @"StructureMaterialSaving\s*:\s*1(\.0+)?\s*[,\)]"))
                {
                    offenders.Add($"{Path.GetRelativePath(SourceRoot, file)}:{i + 1}  {lines[i].Trim()}");
                }
            }
        }

        Assert.True(scanned > 0, $"没有扫到任何源文件（目录：{SourceRoot}）");
        Assert.True(
            offenders.Count == 0,
            "这些地方把结构材料减免写死成 1.0，建筑用户的材料成本会偏高：\n  "
            + string.Join("\n  ", offenders));
    }
}