using Eve.Domain.Planning;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>甘特排期的口径测试。</summary>
/// <remarks>
/// 与 v1 services/plan_gantt.py 的口径逐条对齐。
/// 排期错了用户会看错「什么时候能做完」，比样式错严重得多。
/// </remarks>
public class PlanGanttTests
{
    private static readonly DateTimeOffset Now =
        new(2026, 12, 8, 12, 0, 0, TimeSpan.Zero);

    private static readonly TimeSpan Local = TimeSpan.FromHours(8);

    private static GanttPlan Plan(
        long id, string status = "pending", double seconds = 7200,
        int group = 0, int level = 0, int? parent = null,
        int productTypeId = 0, double? remaining = null) =>
        new(id, $"产物{id}", productTypeId, status, seconds, 1, 1, group, level, parent, remaining);

    [Fact]
    public void Finished_plans_are_not_drawn()
    {
        // 做完的不占横向空间，否则图永远等长。
        var rows = PlanGantt.BuildRows(
            [Plan(1, "completed"), Plan(2, "done"), Plan(3, "pending")], Now, Local);

        Assert.Single(rows);
        Assert.Equal(3, rows[0].PlanId);
    }

    [Fact]
    public void In_progress_uses_remaining_time_not_full_duration()
    {
        // 在产只画剩下的：已经跑掉的那段不占位。
        var rows = PlanGantt.BuildRows(
            [Plan(1, "in_progress", seconds: 36000, remaining: 3600)], Now, Local);

        Assert.Single(rows);
        Assert.Equal(1.0, rows[0].Duration, 3);
    }

    [Fact]
    public void Missing_calculated_time_falls_back_to_runs_times_parallels()
    {
        // 兜底：每流程每并行 2 小时。
        var plan = new GanttPlan(1, "x", 0, "pending", 0, Runs: 3, Parallels: 2, 0, 0, null, null);
        var rows = PlanGantt.BuildRows([plan], Now, Local);

        Assert.Equal(12.0, rows[0].Duration, 3);
    }

    [Fact]
    public void Mother_starts_after_all_children_in_same_group()
    {
        // 母项依赖子项产出，不能一起开跑。
        // 子项 A 2h、子项 B 4h → 母项应从 4h 起（=max(子项结束)），而不是 0 或 6。
        var rows = PlanGantt.BuildRows(
            [
                Plan(1, seconds: 7200, group: 7, level: 1, parent: 100, productTypeId: 10),
                Plan(2, seconds: 14400, group: 7, level: 1, parent: 100, productTypeId: 11),
                Plan(3, seconds: 3600, group: 7, level: 0, productTypeId: 100),
            ],
            Now, Local);

        var mother = rows.Single(r => r.PlanId == 3);
        Assert.Equal(4.0, mother.Start, 3);
    }

    [Fact]
    public void Different_groups_do_not_serialize()
    {
        // 跨组不串行：不同产品各自从 0 起。
        var rows = PlanGantt.BuildRows(
            [
                Plan(1, seconds: 7200, group: 1, level: 0, productTypeId: 100),
                Plan(2, seconds: 7200, group: 2, level: 0, productTypeId: 200),
            ],
            Now, Local);

        Assert.All(rows, r => Assert.Equal(0.0, r.Start, 3));
    }

    [Fact]
    public void Ungrouped_plans_all_start_at_zero()
    {
        var rows = PlanGantt.BuildRows([Plan(1), Plan(2), Plan(3)], Now, Local);
        Assert.All(rows, r => Assert.Equal(0.0, r.Start, 3));
    }

    [Fact]
    public void Max_hours_rounds_up_to_whole_days()
    {
        // 刻度按日期走，不取整到整天的话末端刻度会落在轴外。
        var rows = PlanGantt.BuildRows([Plan(1, seconds: 3600 * 30)], Now, Local);
        var max = PlanGantt.MaxHours(rows);

        Assert.Equal(48, max);
    }

    [Fact]
    public void Short_plans_still_get_the_default_span()
    {
        // 一分钟的任务也铺 48 小时：轴太短会让刻度只剩一两根，看不出时间感。
        // 这是 DefaultMaxHours 的作用，不是「24 小时下限」—— 我第一版断言写错了。
        var rows = PlanGantt.BuildRows([Plan(1, seconds: 60)], Now, Local);
        Assert.Equal(48, PlanGantt.MaxHours(rows));
    }

    [Fact]
    public void Empty_input_uses_default_max_hours()
    {
        Assert.Equal(48, PlanGantt.MaxHours([]));
    }

    [Fact]
    public void End_time_is_converted_to_local_timezone()
    {
        // 库里 started_at 是 naive UTC，直接显示会差一个时区。
        var plan = Plan(1, seconds: 7200);
        var text = PlanGantt.EndTimeText(plan, 2, Now, Local);

        // 现在 12:00 UTC + 2h = 14:00 UTC = 22:00 本地(+8)
        Assert.Equal("12-08 22:00", text);
    }

    [Fact]
    public void In_progress_end_time_uses_real_eta()
    {
        var plan = Plan(1, "in_progress", seconds: 36000, remaining: 3600);
        var text = PlanGantt.EndTimeText(plan, 10, Now, Local);

        // 在产给真实 ETA（现在+剩余1h），而不是排期的 10h 后
        Assert.Equal("12-08 21:00", text);
    }

}