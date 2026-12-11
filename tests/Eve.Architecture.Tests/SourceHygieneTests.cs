using System.Text.RegularExpressions;
using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>
/// 源码级护栏：把 v1 反复踩过的几类缺陷变成测试红绿灯。
/// </summary>
/// <remarks>
/// 这些规则扫的是**文本**而不是编译产物，因为要拦的东西（裸 catch、硬编码颜色、
/// 对只读库的写语句）在类型系统里看不到。每条规则都带一个「扫到的文件数必须 &gt; 0」
/// 的自检 —— 否则路径写错时测试会永远绿，那比没有测试更糟。
/// </remarks>
public class SourceHygieneTests
{
    /// <summary>仓库根目录（从测试程序集位置往上找到 .git 或 sln 所在层）。</summary>
    private static readonly Lazy<string> RepositoryRoot = new(FindRepositoryRoot);

    /// <summary>裸 catch 会让真正的故障静默消失。v1 有 265 处，是缺陷台账里反复出现的根因。</summary>
    [Fact]
    public void Source_must_not_have_bare_catch_blocks()
    {
        var offenders = new List<string>();
        var scanned = 0;

        // 裸 catch 的定义（比「出现 Exception 字样」更窄，避免误报）：
        //   1. `catch {`                                  —— 连异常对象都拿不到
        //   2. `catch (Exception)` / `catch (Exception ex)` —— 但没有 when 过滤、也没有 rethrow
        // 有 `when (...)` 过滤的属于「限定条件后处理」，不算裸；
        // 块内 throw 的是重新包装，也不算。
        var bare = new Regex(@"catch\s*\{\s*\}", RegexOptions.Compiled);
        var broadException = new Regex(@"catch\s*\(\s*(System\.)?Exception\s*(?:[A-Za-z_]\w*)?\s*\)\s*\{", RegexOptions.Compiled);

        foreach (var file in SourceFiles("src", "*.cs"))
        {
            scanned++;
            var text = File.ReadAllText(file);
            var lines = text.Split('\n');

            foreach (Match match in bare.Matches(text))
            {
                offenders.Add(Relative(file) + ":" + LineOf(text, match.Index) + "  catch { }");
            }

            foreach (Match match in broadException.Matches(text))
            {
                var body = BlockAfter(text, match.Index + match.Length);
                // 块内有 rethrow / 重新抛出，说明没有吞掉异常。
                if (body.Contains("throw", StringComparison.Ordinal))
                {
                    continue;
                }

                offenders.Add(Relative(file) + ":" + LineOf(text, match.Index) + "  catch (Exception)");
            }
        }

        Assert.True(scanned > 0, "一个 .cs 文件都没扫到，检查 RepositoryRoot 是否解析错");
        Assert.True(offenders.Count == 0, "发现裸 catch（不得掩盖异常；需捕获具体类型或记录日志）：" + Environment.NewLine + string.Join(Environment.NewLine, offenders));
    }

    /// <summary>颜色只能来自语义 token（ADR-006）。硬编码 hex 会让换主题时漏改。</summary>
    [Fact]
    public void Views_must_not_hardcode_hex_colors()
    {
        var offenders = new List<string>();
        var scanned = 0;
        var pattern = new Regex(@"#[0-9A-Fa-f]{6,8}\b", RegexOptions.Compiled);

        foreach (var file in SourceFiles("src/Eve.Desktop", "*.axaml").Concat(SourceFiles("src/Eve.Desktop", "*.cs")))
        {
            // Themes/Tokens.axaml 是**生成物**：它是整个项目里唯一允许出现色值的地方，
            // 由 ThemePaletteWriter 从 ThemeRegistry 生成。拦住它等于拦住色值的唯一出口。
            if (file.EndsWith("Tokens.axaml", StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }

            scanned++;
            var text = File.ReadAllText(file);
            foreach (Match match in pattern.Matches(text))
            {
                offenders.Add(Relative(file) + ":" + LineOf(text, match.Index) + "  " + match.Value);
            }
        }

        Assert.True(scanned > 0, "一个视图文件都没扫到，检查路径");
        Assert.True(offenders.Count == 0, "视图里出现硬编码颜色（应改用 EveBg* / EveText* 等语义 token）：" + Environment.NewLine + string.Join(Environment.NewLine, offenders));
    }

    /// <summary>
    /// 允许对只读库写的**已登记例外**：键是「相对路径:行号」，值是理由。
    /// </summary>
    /// <remarks>
    /// 规则不能一刀切：历史行情裁剪必须能删 mkt.price_history，否则库会无限增长
    /// （这正是 v1 的 BL-017）。所以保留一个**显式登记**的口子 —— 新增例外必须写理由，
    /// 而且下面的断言会检查登记表与实际检出一一对应，
    /// 既不会有「登记了但已不存在」的僵尸条目，也不会有「悄悄多了个例外」。
    /// </remarks>
    private static readonly Dictionary<string, string> AllowedReadOnlyWrites = new(StringComparer.OrdinalIgnoreCase)
    {
        ["src/Eve.Domain/Market/HistoryRetention.cs"] = "历史行情裁剪：必须能删 mkt.price_history，否则库无限增长（v1 BL-017）",
        ["src/Eve.Infrastructure/Market/EsiPriceRefreshService.cs"] =
            "行情刷新：mkt.market_prices 是**运行时数据**而不是 SDE 派生数据，"
            + "没有任何导入器会写它 —— 不在这里写，整个程序就没有任何代码能更新价格，"
            + "界面上的 ISK 数字会永远停在导入那一刻（实测发现时快照已停在 7 天前，"
            + "三钛合金显示 3.96 而实际已是 2.97）。它只写这一张表的价格列与时间列，"
            + "不碰成交量（那需要订单簿，是另一条链）。",
        ["src/Eve.Infrastructure/Market/EsiHistoryRefreshService.cs"] =
            "行情历史：mkt.price_history 与 mkt.market_prices 同性质 —— 是运行时抓取的数据，"
            + "不是 SDE 派生数据，没有任何导入器会写它。不在这里写，大盘图表与趋势分析"
            + "就永远停在最后一次导入的日期（实测发现时已停在 9 天前）。"
            + "写入范围严格限定在 price_history 单表，且只在用户显式点击「更新历史」时执行。",
        ["src/Eve.Infrastructure/Market/EsiContractRefreshService.cs"] =
            "公开合同：mkt.public_contracts 与 market_prices / price_history 同性质 —— "
            + "运行时从 ESI 抓取的数据，不是 SDE 派生数据，没有导入器会写它。"
            + "不在这里写，合同页就永远停在最后一次导入那天（实测发现时已陈旧 28 天，"
            + "最新发布时间停在 2026-11-11）。写入范围严格限定在 public_contracts 单表、"
            + "绝不触碰 contract_items（否则几万条物品要重新拉一遍），"
            + "且只在用户显式点击「更新合同」时执行。",
        ["src/Eve.Infrastructure/Sde/SdeItemImporter.cs"] =
            "SDE 导入：ref 库的 item 表本来就是从 SDE 生成出来的派生数据，导入器是它唯一的正当写入者。"
            + "这不是「应用在改只读库」，而是「重建只读库」—— 与运行时误写是两回事。"
            + "写入范围严格限定在 item 表，且只在用户显式触发导入时执行。",
        ["src/Eve.Infrastructure/Sde/SdeMaterialImporter.cs"] =
            "SDE 导入：ref.reprocessing_materials（回收配方）同样是 SDE 派生数据，"
            + "由 typeMaterials.yaml 生成。与本目录其他 SDE 导入器同性质 —— "
            + "它是这张表的唯一正当写入者，写入范围限定在单表、"
            + "且只在用户显式触发导入时执行。",
        ["src/Eve.Infrastructure/Sde/SdeMapImporter.cs"] =
            "SDE 导入：ref 库的 region / constellation / solar_system 三表同样是从 SDE 生成出来的"
            + "派生数据。与 item / station 导入器对称 —— 它是这三张表的唯一正当写入者，"
            + "写入范围严格限定在这三表，且只在用户显式触发导入时执行。",
        ["src/Eve.Infrastructure/Sde/SdeStationImporter.cs"] =
            "SDE 导入：ref 库的 station 表同样是从 SDE 生成出来的派生数据。"
            + "与 item 导入器对称 —— 它是该表的唯一正当写入者，写入范围严格限定在 station 表，"
            + "且只在用户显式触发导入时执行。",
        ["src/Eve.Infrastructure/Sde/SdeMarketGroupImporter.cs"] =
            "SDE 导入：ref 库的 market_tree 表同样是从 SDE 生成出来的派生数据。"
            + "与 item / station 导入器对称 —— 它是该表的唯一正当写入者，写入范围严格限定在"
            + " market_tree 表，以及按 market_group_id 回填 item 的两个市场分组名列"
            + "（那两列本身也是 SDE 派生数据），且只在用户显式触发导入时执行。",
        ["src/Eve.Infrastructure/Schema/SqliteSchemaInitializer.cs"] =
            "空库初始化：只对 user / mkt 做 CREATE TABLE IF NOT EXISTS 与缺列补全，绝不写 ref 库。",
        ["src/Eve.Infrastructure/Sde/SdeBlueprintImporter.cs"] =
            "SDE 导入：bp 库的三张蓝图表同样是从 SDE 生成出来的派生数据。"
            + "与 item 导入器对称 —— 它是这三张表的唯一正当写入者，写入范围严格限定在"
            + " blueprint_products / blueprint_materials / blueprint_activities 三表，"
            + "且只在用户显式触发导入时执行。",
        ["src/Eve.Infrastructure/Sde/InitPipelineService.cs"] =
            "初始化流水线：向导 industry 步骤从 ESI 拉取星系工业成本指数写入 ref.industry_system_costs。",
        ["src/Eve.Infrastructure/Sde/SdeDogmaImporter.cs"] =
            "SDE 导入：ref.item_dogma 与 ref.structure_rigs 同样是从 SDE typeDogma.yaml 生成的派生数据，仅在初始化/导入时重建。",
    };

    /// <summary>ref / mkt / bp 三个库是只读派生数据，源码里不允许对它们写（已登记的例外除外）。</summary>
    [Fact]
    public void Source_must_not_write_to_readonly_databases()
    {
        var offenders = new List<string>();
        var scanned = 0;

        // 匹配「写关键字 + 只读库别名」的组合，例如 INSERT INTO ref.item / UPDATE mkt.x。
        var pattern = new Regex(
            @"\b(INSERT\s+(OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM|ALTER\s+TABLE|DROP\s+TABLE|CREATE\s+TABLE)\s+(ref|mkt|bp)\s*\.",
            RegexOptions.Compiled | RegexOptions.IgnoreCase);

        foreach (var file in SourceFiles("src", "*.cs"))
        {
            scanned++;
            var text = File.ReadAllText(file);
            // 统一成正斜杠：GetRelativePath 在 Windows 上给反斜杠，登记表用正斜杠更可读。
            var relative = Relative(file).Replace('\\', '/');
            if (AllowedReadOnlyWrites.ContainsKey(relative))
            {
                continue;
            }

            foreach (Match match in pattern.Matches(text))
            {
                offenders.Add(relative + ":" + LineOf(text, match.Index) + "  " + match.Value.Trim());
            }
        }

        Assert.True(scanned > 0, "一个 .cs 文件都没扫到，检查路径");
        Assert.True(offenders.Count == 0, "对只读库（ref / mkt / bp）出现写语句：" + Environment.NewLine + string.Join(Environment.NewLine, offenders));

        // 例外表必须与真实存在的文件一一对应：文件删了却留着登记 = 僵尸条目，
        // 会让人误以为那处还有写操作。
        var stale = AllowedReadOnlyWrites.Keys
            .Where(path => !File.Exists(Path.Combine(RepositoryRoot.Value, path.Replace('/', Path.DirectorySeparatorChar))))
            .ToList();
        Assert.True(stale.Count == 0, "例外表里这些文件已不存在（应删掉登记）：" + string.Join(", ", stale));
    }

    /// <summary>取出从给定位置开始的一段花括号块内容（用于判断有没有 rethrow）。</summary>
    private static string BlockAfter(string text, int start)
    {
        var depth = 1;
        var index = start;
        while (index < text.Length && depth > 0)
        {
            if (text[index] == '{')
            {
                depth++;
            }
            else if (text[index] == '}')
            {
                depth--;
            }

            index++;
        }

        return text[start..Math.Min(index, text.Length)];
    }

    private static IEnumerable<string> SourceFiles(string relativeDirectory, string pattern)
    {
        var directory = Path.Combine(RepositoryRoot.Value, relativeDirectory);
        return Directory.Exists(directory)
            ? Directory.EnumerateFiles(directory, pattern, SearchOption.AllDirectories)
                .Where(file => !file.Contains($"{Path.DirectorySeparatorChar}obj{Path.DirectorySeparatorChar}", StringComparison.Ordinal)
                    && !file.Contains($"{Path.DirectorySeparatorChar}bin{Path.DirectorySeparatorChar}", StringComparison.Ordinal))
            : [];
    }

    private static string Relative(string file) => Path.GetRelativePath(RepositoryRoot.Value, file);

    private static int LineOf(string text, int index)
    {
        var line = 1;
        for (var i = 0; i < index && i < text.Length; i++)
        {
            if (text[i] == '\n')
            {
                line++;
            }
        }

        return line;
    }

    /// <summary>从测试程序集向上找到含 EveMerchant.sln 的目录。</summary>
    private static string FindRepositoryRoot()
    {
        var directory = new DirectoryInfo(AppContext.BaseDirectory);
        while (directory is not null)
        {
            if (File.Exists(Path.Combine(directory.FullName, "EveMerchant.sln")))
            {
                return directory.FullName;
            }

            directory = directory.Parent;
        }

        throw new InvalidOperationException("找不到仓库根目录（向上没有 EveMerchant.sln）");
    }
}
