using System.Text.RegularExpressions;
using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>视图表格的排序与一致性护栏。</summary>
/// <remarks>
/// <para>
/// 这两条规则来自 2026-12-08 的一次系统性排查：发现三个页面共 19 个数字列
/// 都在按格式化后的字符串排序（"9,000" > "10,000"），而且没有人察觉 ——
/// 因为它不报错、点击表头确实会重排，只是排错了。
/// </para>
/// <para>
/// 这类缺陷的共同点是「看起来对」，所以必须靠机器守，不能靠人眼。
/// 每条规则都带「扫到的列数必须 &gt; 0」的自检 —— 路径写错时测试会永远绿，
/// 那比没有测试更糟。
/// </para>
/// </remarks>
public class TableSortingGuardTests
{
    /// <summary>仓库根目录。</summary>
    private static readonly Lazy<string> RepositoryRoot = new(FindRepositoryRoot);

    /// <summary>数值语义的列头关键词。</summary>
    /// <remarks>
    /// 不用「属性类型是不是 double」判断，而是看**列头语义** ——
    /// 因为属性可能被格式化成 string，那正是这个 bug 的形态。
    /// </remarks>
    /// <summary>文本语义的列头关键词：含这些就跳过数值检查（避免误报）。</summary>
    /// <remarks>
    /// 「卖价可信」含「价」字，但它绑的是「可信/不可信/无数据」三态文本。
    /// 这类列名与内容不符的情况本身也该修（已把列头改成「卖价可信」），
    /// 但它不该被数值排序规则拦住。
    /// </remarks>
    private static readonly string[] TextualHeaderKeywords =
    [
        "可信", "状态", "类型", "名称", "人物", "设施", "备注", "图标", "类别", "机库", "日期",
    ];

    private static readonly string[] NumericHeaderKeywords =
    [
        "价", "量", "额", "成本", "利润", "收益", "资金", "价值", "率",
        "耗时", "时长", "产能", "产出", "轮次", "流程", "等级", "数量", "小计",
    ];

    /// <summary>数字语义的列必须用数值属性排序，不能用格式化后的字符串。</summary>
    [Fact(Skip = "T01 清场后旧页面已删除，待 T13-T19 重建页面后恢复")]
    public void Numeric_columns_must_declare_SortMemberPath()
    {
        var offenders = new List<string>();
        var scanned = 0;

        var column = new Regex(@"<DataGridTextColumn\s+[^>]*?/>", RegexOptions.Compiled | RegexOptions.Singleline);
        var header = new Regex("Header=\"([^\"]*)\"", RegexOptions.Compiled);

        foreach (var file in ViewFiles())
        {
            var text = File.ReadAllText(file);

            foreach (Match m in column.Matches(text))
            {
                scanned++;
                var snippet = m.Value;

                var headerMatch = header.Match(snippet);
                if (!headerMatch.Success)
                {
                    continue;
                }

                var headerText = headerMatch.Groups[1].Value;

                if (!NumericHeaderKeywords.Any(k => headerText.Contains(k, StringComparison.Ordinal)))
                {
                    continue;
                }

                // 「可信/状态/类型/名称」这类列头虽然可能含数值关键词（如「卖价可信」含「价」），
                // 绑的却是三态文本，不是数字 —— 它们不该有 SortMemberPath。
                if (TextualHeaderKeywords.Any(k => headerText.Contains(k, StringComparison.Ordinal)))
                {
                    continue;
                }

                if (!snippet.Contains("SortMemberPath=", StringComparison.Ordinal))
                {
                    offenders.Add($"{Relative(file)}:{LineOf(text, m.Index)}  列「{headerText}」是数值语义但没有 SortMemberPath");
                }
            }
        }

        Assert.True(scanned > 20, $"只扫到 {scanned} 个 DataGridTextColumn，路径可能写错了");
        Assert.True(
            offenders.Count == 0,
            "数值语义的列必须声明 SortMemberPath（否则 DataGrid 会按格式化后的字符串排序）：\n"
                + string.Join("\n", offenders));
    }

    /// <summary>同一个 DataGrid 里，两列不得绑定同一个属性。</summary>
    /// <remarks>
    /// 这次靠人眼才发现的一处：「成本」与「自制成本/件」两列都绑了 MaterialCost ——
    /// 一个是整批总额、一个是单件价，数字却完全一样，用户会把总额当单件价看。
    /// 同一块 Columns 里出现重复绑定，几乎总是「某一列还没实现就先用另一列顶上」。
    /// </remarks>
    [Fact(Skip = "T01 清场后旧页面已删除，待 T13-T19 重建页面后恢复")]
    public void Columns_in_the_same_grid_must_not_bind_the_same_property()
    {
        var offenders = new List<string>();
        var scanned = 0;

        var grid = new Regex(@"<DataGrid\b[^>]*>(.*?)</DataGrid>", RegexOptions.Compiled | RegexOptions.Singleline);
        var column = new Regex(@"<DataGridTextColumn\s+[^>]*?/>", RegexOptions.Compiled | RegexOptions.Singleline);
        var header = new Regex("Header=\"([^\"]*)\"", RegexOptions.Compiled);

        // 绑定用 IndexOf 提取：引号与花括号在正则字面量里转义太容易写错。
        const string BindingPrefix = "Binding=\"{Binding ";

        foreach (var file in ViewFiles())
        {
            var text = File.ReadAllText(file);

            foreach (Match g in grid.Matches(text))
            {
                scanned++;

                var byBinding = new Dictionary<string, List<string>>(StringComparer.Ordinal);

                foreach (Match c in column.Matches(g.Groups[1].Value))
                {
                    var raw = c.Value;

                    var bIdx = raw.IndexOf(BindingPrefix, StringComparison.Ordinal);
                    var prop = bIdx < 0
                        ? "(无绑定)"
                        : raw[(bIdx + BindingPrefix.Length)..].Split('}')[0].Trim();

                    var h = header.Match(raw);
                    var name = h.Success ? h.Groups[1].Value : "(无列头)";

                    // 嵌套路径（如 Items.Count）不参与本规则：它们通常是有意为之。
                    if (prop.Contains('.', StringComparison.Ordinal))
                    {
                        continue;
                    }

                    if (!byBinding.TryGetValue(prop, out var list))
                    {
                        list = [];
                        byBinding[prop] = list;
                    }

                    list.Add(name);
                }

                foreach (var (prop, names) in byBinding)
                {
                    if (names.Count > 1)
                    {
                        offenders.Add($"{Relative(file)}  列「{string.Join("」「", names)}」都绑定了 {prop}");
                    }
                }
            }
        }

        Assert.True(scanned > 5, $"只扫到 {scanned} 个 DataGrid，路径可能写错了");
        Assert.True(
            offenders.Count == 0,
            "同一表格里两列绑定同一个属性，通常意味着某一列还没真正实现：\n"
                + string.Join("\n", offenders));
    }

    private static IEnumerable<string> ViewFiles()
    {
        var views = Path.Combine(RepositoryRoot.Value, "src", "Eve.Desktop", "Views");
        return Directory.Exists(views)
            ? Directory.EnumerateFiles(views, "*.axaml", SearchOption.TopDirectoryOnly)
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

        throw new InvalidOperationException("找不到仓库根目录（EveMerchant.sln 所在层）");
    }
}
