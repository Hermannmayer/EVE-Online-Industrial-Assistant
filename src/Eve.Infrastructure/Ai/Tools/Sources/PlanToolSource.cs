using System.Text.Json.Nodes;
using Eve.Application.Queries;
using Eve.Domain.Ai.Tools;
using Eve.Infrastructure.Ai.Tools;

namespace Eve.Infrastructure.Ai.Tools.Sources;

/// <summary>生产计划类工具。</summary>
/// <remarks>
/// <para>
/// **只暴露计划里已经算好的指标**，不在工具层重算利润/利润率：
/// 那些数在计划保存时就由领域层算好并落库了，重算一遍必然与计划页显示的数字不一致，
/// 而「AI 说能赚 500 万、计划页说亏 30 万」是最伤信任的一种失败。
/// </para>
/// </remarks>
public sealed class PlanToolSource : IAiToolSource
{
    private readonly IPlanQuery _plans;

    /// <summary>创建来源。</summary>
    /// <param name="plans">计划查询。</param>
    public PlanToolSource(IPlanQuery plans)
    {
        ArgumentNullException.ThrowIfNull(plans);
        _plans = plans;
        Specs = Build();
    }

    /// <inheritdoc />
    public IReadOnlyList<ToolSpec> Specs { get; }

    private List<ToolSpec> Build() =>
    [
        new ToolSpec(
            "plan.list",
            "生产计划列表（产品、可跑次数、状态、利润、利润率、ISK/小时）。可按状态筛选。用户问「我有哪些计划」「哪个计划最赚」时用。",
            new JsonObject
            {
                ["type"] = "object",
                ["properties"] = new JsonObject
                {
                    ["status"] = new JsonObject { ["type"] = "string" },
                },
            },
            args => List(args),
            ToolSpec.DefaultMaxRows,
            ["user.db.production_plans"]),

        new ToolSpec(
            "plan.metrics",
            "单个计划的全部指标（成本、收入、利润、利润率、ISK/小时、设施、人物、材料是否齐备）。用户问「这个计划具体怎么样」时用。",
            new JsonObject
            {
                ["type"] = "object",
                ["properties"] = new JsonObject
                {
                    ["plan_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
                },
                ["required"] = new JsonArray("plan_id"),
            },
            args => Metrics(args),
            ToolSpec.DefaultMaxRows,
            ["user.db.production_plans"]),
    ];

    /// <summary>计划列表。</summary>
    private object List(IReadOnlyDictionary<string, object?> args)
    {
        var status = args.TryGetValue("status", out var raw) && raw is string text
            ? text.Trim()
            : string.Empty;

        return _plans.ListAll()
            .Where(row => status.Length == 0
                || string.Equals(row.Status ?? string.Empty, status, StringComparison.Ordinal))
            .Select(row => new
            {
                id = row.Id,
                product_name = row.ProductName ?? string.Empty,
                runs = row.Runs,
                parallels = row.Parallels,
                status = row.Status ?? string.Empty,
                activity = row.Activity ?? string.Empty,
                profit = row.Profit,
                margin = row.MarketMargin,
                personal_margin = row.PersonalMargin,
                isk_per_hour = row.IskPerHour,
            })
            .Cast<object>()
            .ToList();
    }

    /// <summary>单个计划的完整指标。</summary>
    private object Metrics(IReadOnlyDictionary<string, object?> args)
    {
        var planId = ToLong(args["plan_id"]);
        var row = _plans.ListAll().FirstOrDefault(item => item.Id == planId);

        if (row is null)
        {
            // 空列表而不是抛：模型看到 [] 会懂「没这个计划」。
            return new List<object>();
        }

        return new List<object>
        {
            new
            {
                id = row.Id,
                product_type_id = row.ProductTypeId,
                product_name = row.ProductName ?? string.Empty,
                blueprint_type_id = row.BlueprintTypeId,
                runs = row.Runs,
                parallels = row.Parallels,
                me_level = row.MeLevel,
                te_level = row.TeLevel,
                facility = row.Facility ?? string.Empty,
                character_name = row.CharacterName ?? string.Empty,
                status = row.Status ?? string.Empty,
                activity = row.Activity ?? string.Empty,
                profit = row.Profit,
                margin = row.MarketMargin,
                personal_margin = row.PersonalMargin,
                material_cost = row.MaterialCost,
                isk_per_hour = row.IskPerHour,
                daily_output = row.DailyOutput,
                calculated_time = row.CalculatedTime,
                // 材料是否齐备直接影响「现在能不能开工」，模型必须知道。
                materials_ready = row.MaterialsReady,
                notes = row.Notes ?? string.Empty,
                created_at = row.CreatedAt ?? string.Empty,
            },
        };
    }

    private static long ToLong(object? value) => value switch
    {
        long l => l,
        int i => i,
        double d => (long)d,
        _ => 0,
    };
}
