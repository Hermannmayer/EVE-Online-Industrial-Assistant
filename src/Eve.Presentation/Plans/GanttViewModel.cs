using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;
using Eve.Domain.Planning;

namespace Eve.Presentation.Plans;

/// <summary>甘特图的一根柱形条（界面用）。</summary>
/// <param name="source">排期结果。</param>
/// <param name="colorIndex">配色索引（按行号循环取调色板）。</param>
public sealed class GanttBarViewModel(GanttRow source, int colorIndex, double pixelsPerHour) : ViewModelBase
{
    /// <summary>每小时占多少像素（由页面上的粒度滑块给出）。</summary>
    /// <remarks>
    /// 可调但**不按容器宽度拉伸** —— 拉伸会让「时长翻倍」看起来和三小时的条一样长，
    /// 那就失去了甘特图的意义。缩放只改每小时的像素，比例关系始终成立。
    /// </remarks>
    private readonly double _pixelsPerHour = pixelsPerHour;

    /// <summary>计划 id。</summary>
    public long PlanId => source.PlanId;

    /// <summary>显示名。</summary>
    public string Name => source.Name;

    /// <summary>起跑偏移（小时）。</summary>
    public double Start => source.Start;

    /// <summary>时长（小时）。</summary>
    public double Duration => source.Duration;

    /// <summary>末端完成时刻文案。</summary>
    public string EndText => source.EndText;

    /// <summary>配色索引。</summary>
    public int ColorIndex => colorIndex;

    /// <summary>时长文案（便于列表里读具体值）。</summary>
    public string DurationText => source.Duration.ToString("0.0", CultureInfo.InvariantCulture) + " h";

    /// <summary>柱形条像素宽度。</summary>
    /// <remarks>
    /// **不能直接用 Duration 当初值绑**：那是小时数（如 61.2），
    /// 绑上去柱子只有 61 像素宽，与时间轴刻度对不上。
    /// 这里按 FixedPixelsPerHour 换算，并对极短的任务给一个最小可见宽度 ——
    /// 十分钟的条按比例只有 2 像素，用户会以为那里没东西。
    /// </remarks>
    public double BarWidth => Math.Max(3, source.Duration * _pixelsPerHour);

    /// <summary>柱形条左侧留白（像素），代表起跑偏移。</summary>
    public double BarOffset => Math.Max(0, source.Start * _pixelsPerHour);

    /// <summary>起跑文案。</summary>
    public string StartText => source.Start <= 0
        ? "立即"
        : "+" + source.Start.ToString("0.0", CultureInfo.InvariantCulture) + " h";
}

/// <summary>生产甘特图页：按 BOM 依赖排期。</summary>
/// <remarks>
/// <para>
/// v1 工业制造页的第三视图。排期算法在 <see cref="PlanGantt"/>（已 11 项测试覆盖），
/// 本类只做数据转换与展示。
/// </para>
/// <para>
/// **图形绘制放在视图层**：本类只产出「起跑 / 时长 / 末端时刻」，
/// 具体画多宽取决于视图像素宽度，那是视图的事。
/// </para>
/// </remarks>
public sealed partial class GanttViewModel : ViewModelBase
{
    private readonly IPlanQuery? _query;

    /// <summary>创建页面。</summary>
    /// <param name="query">计划查询；null 表示数据库不可用。</param>
    public GanttViewModel(IPlanQuery? query)
    {
        _query = query;
        StatusText = query is null ? "数据库不可用：请检查数据目录下的 user.db" : "就绪";
    }

    /// <summary>柱形条。</summary>
    public ObservableCollection<GanttBarViewModel> Bars { get; } = [];

    /// <summary>状态栏文案。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>时间轴上限（小时）。</summary>
    [ObservableProperty]
    public partial int MaxHours { get; set; } = PlanGantt.DefaultMaxHours;

    /// <summary>是否已做过首次加载。</summary>
    /// <summary>Pixel width of the whole gantt area.</summary>
    /// <remarks>
    /// Must be computed explicitly: the row template is a Grid with a 200px label
    /// column plus a star column, and a star column needs a determinate parent width.
    /// An ItemsControl inside a ScrollViewer sizes to its content instead, so the two
    /// wait on each other and both resolve to 0 -- which is why no bars were drawn
    /// even though the view model produced bar widths of 150-823 px.
    /// Composition: 200 label + axis (12 px per hour) + 200 trailing text.
    /// </remarks>
    public double CanvasWidth => 200 + (MaxHours * PixelsPerHour) + 200;

    /// <summary>Pixels per hour on the time axis.</summary>
    /// <remarks>
    /// 10-80 px/h. Below 10 a one-hour bar is a sliver, above 80 a long plan runs off
    /// any screen. Zooming rebuilds the bars from the rows already loaded -- re-querying
    /// the database on every slider step would make dragging unusable.
    /// </remarks>
    [ObservableProperty]
    public partial double PixelsPerHour { get; set; } = 12;

    /// <summary>Rows from the last load, kept so zooming need not re-query.</summary>
    private IReadOnlyList<GanttRow> _rows = [];

    /// <summary>Rebuild the bars at the current zoom.</summary>
    /// <remarks>纯内存操作，无副作用。</remarks>
    private void RebuildBars()
    {
        Bars.Clear();
        for (var i = 0; i < _rows.Count; i++)
        {
            Bars.Add(new GanttBarViewModel(_rows[i], i % 6, PixelsPerHour));
        }
    }

    /// <summary>时间粒度变化后重画（含横轴总宽）。</summary>
    /// <param name="value">New pixels per hour.</param>
    /// <remarks>纯通知与内存重画。</remarks>
    partial void OnPixelsPerHourChanged(double value)
    {
        OnPropertyChanged(nameof(CanvasWidth));
        RebuildBars();
    }

    /// <summary>Notify CanvasWidth when MaxHours changes.</summary>
    /// <param name="value">New value.</param>
    /// <remarks>Pure notification.</remarks>
    partial void OnMaxHoursChanged(int value) => OnPropertyChanged(nameof(CanvasWidth));
    private bool _loaded;

    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>副作用：读 user 库。</remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>重新排期。</summary>
    /// <remarks>副作用：读 user 库。</remarks>
    [RelayCommand]
    public void Reload()
    {
        Bars.Clear();

        if (_query is null)
        {
            StatusText = "数据库不可用：请检查数据目录下的 user.db";
            return;
        }

        try
        {
            var now = DateTimeOffset.UtcNow;
            var plans = _query.ListAll().Select(ToGanttPlan).ToList();
            var rows = PlanGantt.BuildRows(plans, now, TimeZoneInfo.Local.GetUtcOffset(now));

            _rows = rows;
            RebuildBars();

            MaxHours = PlanGantt.MaxHours(rows);

            var skipped = _query.ListAll().Count(p => p.Status is "completed" or "done");
            StatusText = rows.Count > 0
                ? $"{rows.Count} 条产线排期，总跨度 {MaxHours} 小时"
                    + (skipped > 0 ? $"（{skipped} 条已完工，不参与排期）" : string.Empty)
                : skipped > 0
                    ? $"全部 {skipped} 条计划已完工，没有需要排期的产线"
                    : "还没有生产计划。";
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    /// <summary>把计划行转成排期输入。</summary>
    /// <param name="row">计划行。</param>
    /// <returns>排期摘要。</returns>
    /// <remarks>纯转换，无副作用。</remarks>
    private static GanttPlan ToGanttPlan(PlanListRow row) => new(
        row.Id,
        row.ProductName,
        row.ProductTypeId,
        row.Status,
        row.CalculatedTime,
        row.Runs,
        row.Parallels,
        row.GroupNumber,
        row.SubLevel,
        row.ComponentParentTypeId,
        RemainingSeconds(row));

    /// <summary>算倒计时剩余秒数。</summary>
    /// <param name="row">计划行。</param>
    /// <returns>剩余秒数；非在产 / 无 started_at / 无时长时为 null。</returns>
    /// <remarks>
    /// <para>
    /// 与 v1 的 <c>plan_execution.remaining_seconds</c> 对齐：
    /// 已超时返回**负值**（不夹到 0）—— 调用方据此能区分「刚好跑完」和「早该跑完了」。
    /// </para>
    /// <para>
    /// **started_at 是 naive UTC**（存储格式 <c>yyyy-MM-dd HH:mm:ss</c>，无时区后缀）。
    /// 拿它和本地时间比较会让剩余时长整体偏掉一个时区。
    /// </para>
    /// </remarks>
    private static double? RemainingSeconds(PlanListRow row)
    {
        var status = (row.Status ?? string.Empty).ToLowerInvariant();
        if (status is not ("in_progress" or "running"))
        {
            return null;
        }

        if (string.IsNullOrWhiteSpace(row.StartedAt) || row.CalculatedTime <= 0)
        {
            return null;
        }

        if (!DateTime.TryParse(
                row.StartedAt,
                CultureInfo.InvariantCulture,
                DateTimeStyles.None,
                out var started))
        {
            return null;
        }

        // 库里是 naive UTC，按 UTC 解释后与现在比较。
        var startedUtc = DateTime.SpecifyKind(started, DateTimeKind.Utc);
        var elapsed = DateTime.UtcNow - startedUtc;
        return row.CalculatedTime - elapsed.TotalSeconds;
    }

    /// <summary>判断异常是否来自 SQLite。</summary>
    /// <param name="exception">异常。</param>
    /// <returns>是数据库异常时为 true。</returns>
    /// <remarks>按类型命名空间判断，Presentation 层不引用 Microsoft.Data.Sqlite。</remarks>
    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}