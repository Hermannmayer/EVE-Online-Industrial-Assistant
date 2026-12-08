using System.Text.RegularExpressions;
using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>计划复用的字段清单守卫。</summary>
/// <remarks>
/// <para>
/// v1 的 <c>reset_plan_for_reuse</c> 要清 9 个字段，每个都有具体理由
/// （最易漏的是 <c>actual_output_runs</c>：不清它，待下线判定会认为已回填过，
/// 复用的第二轮不再弹回填窗，产出/成本沿用上一轮旧值）。
/// </para>
/// <para>
/// 这条守卫扫源码文本，防止后人精简 SQL 时漏掉字段 ——
/// 漏了不报错，只在用户复用计划时表现为「数字不对」。
/// </para>
/// </remarks>
public class PlanResetFieldTests
{
    /// <summary>复用必须清空的字段（v1 口径，一个都不能少）。</summary>
    private static readonly string[] RequiredClears =
    [
        "started_at",
        "completed_at",
        "deposited",
        "material_short",
        "deducted_materials",
        "material_cost_snapshot",
        "actual_output_runs",
        "bp_attempt_short",
        "assigned_blueprint_id",
    ];

    [Fact]
    public void Reset_for_reuse_must_clear_all_nine_fields()
    {
        var root = FindRoot();
        var file = Path.Combine(root, "src", "Eve.Infrastructure", "Commands", "SqlitePlanExecutionCommand.cs");
        Assert.True(File.Exists(file), "找不到 " + file);

        var text = File.ReadAllText(file);

        // 定位 ResetSql 常量块。
        var start = text.IndexOf("private const string ResetSql", StringComparison.Ordinal);
        Assert.True(start > 0, "找不到 ResetSql 常量");

        var whereIndex = text.IndexOf("WHERE id = $id", start, StringComparison.Ordinal);
        var end = text.IndexOf(';', whereIndex, StringComparison.Ordinal);
        Assert.True(end > start, "ResetSql 结构异常");

        var sql = text[start..end];

        var missing = RequiredClears
            .Where(field => !sql.Contains(field, StringComparison.Ordinal))
            .ToList();

        Assert.True(
            missing.Count == 0,
            "复用 SQL 漏了这些字段：\n  " + string.Join("\n  ", missing));
    }

    private static string FindRoot()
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

        throw new InvalidOperationException("找不到仓库根目录");
    }
}

