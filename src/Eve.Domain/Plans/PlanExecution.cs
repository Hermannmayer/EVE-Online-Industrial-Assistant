using System.Globalization;

namespace Eve.Domain.Plans;

/// <summary>计划的运行状态常量（与 v1 的 core.constants 一致）。</summary>
/// <remarks>
/// 用字符串而不是 enum：这些值直接来自数据库的 status 列，
/// 加 enum 会在读到一个没见过的状态时抛异常，而那时正确的行为是「当成未知状态、不崩」。
/// </remarks>
public static class PlanStatus
{
    /// <summary>进行中（倒计时在走）。</summary>
    public const string InProgress = "in_progress";

    /// <summary>运行中（与 in_progress 同义，历史上两个值都写进去过）。</summary>
    public const string Running = "running";

    /// <summary>已造完、待下线。</summary>
    public const string Ready = "ready";

    /// <summary>待生产（还没有扣料启动）。</summary>
    /// <remarks>
    /// v1 <c>core/constants.py::PLAN_STATUS_PENDING</c>。启动的唯一合法前置状态；
    /// 启动的条件 UPDATE 用 <c>status='pending'</c> 作白名单，**不能用「不等于某几个终态」的黑名单**——
    /// 黑名单漏掉 <c>ready</c> 会让「已到期待下线」的计划被二次启动，二次扣料并覆盖撤销快照，
    /// 撤销时只退一轮，净丢一轮材料。
    /// </remarks>
    public const string Pending = "pending";

    /// <summary>已下线（成品已入库、材料已变成成品）。</summary>
    public const string Completed = "completed";

    /// <summary>已下线（与 completed 同义的历史别名）。</summary>
    public const string Done = "done";

    /// <summary>算作「正在进行」的状态集合。</summary>
    /// <remarks>**两个值都要收**：只认一个会让另一半数据算不出倒计时，而界面会显示空白。</remarks>
    public static IReadOnlyList<string> RunningStatuses { get; } = [InProgress, Running];

    /// <summary>已锁料的状态集合：材料已物理扣减、还没返还或转成成品。</summary>
    /// <remarks>v1 <c>PLAN_LOCKED_STATUSES</c>。撤销启动只能从这些状态出发。</remarks>
    public static IReadOnlyList<string> LockedStatuses { get; } = [InProgress, Running, Ready];

    /// <summary>已结束的状态集合（不再占用材料，也不再参与需求聚合）。</summary>
    /// <remarks>
    /// v1 <c>PLAN_TERMINAL_STATUSES</c>。**没有 cancelled**：v1 撤销后把行写回 <c>pending</c>，
    /// 状态全集里就没有这个值；v2 自造一个会让 v1 把该行读成「既非活跃也非终态」的未知状态。
    /// </remarks>
    public static IReadOnlyList<string> TerminalStatuses { get; } = [Completed, Done];

    /// <summary>是否是「正在进行」。</summary>
    /// <param name="status">库里的状态值。</param>
    /// <returns>true 表示倒计时在走。</returns>
    /// <remarks>大小写敏感：状态值是代码写入的固定字面量，不该有大小写变体。纯函数。</remarks>
    public static bool IsRunning(string? status)
        => status is not null && RunningStatuses.Contains(status, StringComparer.Ordinal);
}

/// <summary>计划执行的纯计算。</summary>
/// <remarks>
/// <para>
/// 从 v1 的 <c>plan_execution.py</c> 抽出的不碰库的那部分。
/// 带 IO 的（start_plan / complete_plan / cancel_plan）尚未移植。
/// </para>
/// <para>
/// **时间一律用 UTC 且不带时区信息**：v1 的 started_at 以
/// <c>%Y-%m-%d %H:%M:%S</c> 存 naive UTC。带时区的 now 传进来要先剥掉，
/// 否则算出来的剩余时间会整体偏移一个时区。
/// </para>
/// </remarks>
public static class PlanExecution
{
    /// <summary>库里时间列的格式。</summary>
    public const string TimeFormat = "yyyy-MM-dd HH:mm:ss";

    /// <summary>倒计时剩余秒数。</summary>
    /// <param name="status">计划状态。</param>
    /// <param name="startedAt">开始时间（库里那个字符串）。</param>
    /// <param name="calculatedTimeSeconds">单次时长（秒）。</param>
    /// <param name="now">当前时间；null 用系统 UTC。
    /// **可注入是为了能测**，否则只能靠等真实时间来验证。</param>
    /// <returns>
    /// 剩余秒数；已超时返回负值。
    /// **不满足计算条件时返回 null**（非进行中 / 没开始时间 / 时长 ≤ 0 / 时间串解析失败）。
    /// </returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static int? RemainingSeconds(
        string? status,
        string? startedAt,
        double calculatedTimeSeconds,
        DateTimeOffset? now = null)
    {
        if (!PlanStatus.IsRunning(status))
        {
            return null;
        }

        if (string.IsNullOrWhiteSpace(startedAt) || calculatedTimeSeconds <= 0)
        {
            return null;
        }

        if (!DateTime.TryParseExact(
            startedAt,
            TimeFormat,
            CultureInfo.InvariantCulture,
            DateTimeStyles.None,
            out var started))
        {
            // 时间串坏了不给一个「看起来正常」的数字 —— 那会让人以为进度正常。
            return null;
        }

        // 统一成不带时区的 UTC：传入的 now 若带时区先换成 UTC 再剥，
        // 而不是直接 replace 掉偏移（那会把本地时间当成 UTC 用）。
        var current = (now ?? DateTimeOffset.UtcNow).UtcDateTime;

        var finish = started.AddSeconds(calculatedTimeSeconds);
        return (int)(finish - current).TotalSeconds;
    }

    /// <summary>按「剩余秒数 + 单次时长」算完成百分比。</summary>
    /// <param name="remainingSeconds">剩余秒数（可为负）。</param>
    /// <param name="totalSeconds">单次总时长。</param>
    /// <returns>0–100 的百分比；参数不可用时返回 null。</returns>
    /// <remarks>
    /// 夹在 [0,100]：超时的计划显示 100% 而不是 250%，
    /// 否则进度条会溢出容器、在界面上变成一个错位的色块。
    /// 纯函数，无副作用。
    /// </remarks>
    public static double? ProgressPercent(int? remainingSeconds, double totalSeconds)
    {
        if (remainingSeconds is null || totalSeconds <= 0)
        {
            return null;
        }

        var elapsed = totalSeconds - remainingSeconds.Value;
        return Math.Clamp(elapsed / totalSeconds * 100.0, 0, 100);
    }
}
