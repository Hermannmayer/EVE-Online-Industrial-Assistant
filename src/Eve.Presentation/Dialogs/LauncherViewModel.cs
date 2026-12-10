using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Capacity;
using Eve.Domain.Capacity;

namespace Eve.Presentation.Dialogs;

/// <summary>One recommended start.</summary>
/// <param name="Assignment">The match the planner made.</param>
public sealed record LauncherRowViewModel(LauncherAssignment Assignment)
{
    /// <summary>Product name.</summary>
    public string Name => Assignment.Name;

    /// <summary>Character that will run it.</summary>
    public string Character => Assignment.Character;

    /// <summary>Line type, as a label.</summary>
    public string LineLabel => CapacityLine.Label(Assignment.Line);

    /// <summary>Profit per hour.</summary>
    public string IskPerHourText =>
        Assignment.IskPerHour.ToString("N0", CultureInfo.CurrentCulture) + " ISK/h";

    /// <summary>Plan id, shown so the row can be found in the plan table.</summary>
    public long PlanId => Assignment.PlanId;
}

/// <summary>The line launcher: which pending plans can start right now.</summary>
/// <remarks>
/// <para>
/// Answers the question the plan table cannot: "I have twelve plans waiting and three free
/// lines — which three". The ranking lives in <see cref="LauncherPlanner"/> so it can be
/// checked without a window.
/// </para>
/// <para>
/// Free lines are counted from jobs actually running, not from queued plans: a plan that is
/// queued but not started does not occupy a line, and counting it would make the launcher
/// recommend starts that immediately fail.
/// </para>
/// </remarks>
public sealed partial class LauncherViewModel : ViewModelBase
{
    private readonly ICharCapacityQuery? _capacity;
    private readonly Eve.Application.Queries.IPlanQuery? _plans;
    private readonly Func<long, string?>? _start;

    /// <summary>Create the model.</summary>
    /// <param name="capacity">Line capacity per character.</param>
    /// <param name="plans">Pending plans to choose from.</param>
    /// <param name="start">Starts one plan; returns an error message, or null on success.</param>
    public LauncherViewModel(
        ICharCapacityQuery? capacity,
        Eve.Application.Queries.IPlanQuery? plans,
        Func<long, string?>? start)
    {
        _capacity = capacity;
        _plans = plans;
        _start = start;
        Reload();
    }

    /// <summary>Recommended starts, best first.</summary>
    public ObservableCollection<LauncherRowViewModel> Rows { get; } = [];

    /// <summary>Candidates that could not be placed.</summary>
    public ObservableCollection<string> Skipped { get; } = [];

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Recompute the recommendation.</summary>
    [RelayCommand]
    public void Reload()
    {
        Rows.Clear();
        Skipped.Clear();

        if (_capacity is null || _plans is null)
        {
            StatusText = "产线数据不可用：数据库未就绪。";
            return;
        }

        try
        {
            // 两种计数口径单独用都不对，必须合起来：
            // · includePlanned: true 列出所有角色，但把「排队中」的计划也算成占用 ——
            //   而我们正要把这些待排计划放进空位，用它会得出「一条空位都没有」；
            // · includePlanned: false 只算运行中的，但只列**有运行任务**的角色 ——
            //   本机此刻没有任何任务在跑，于是它返回零行。
            // 所以：名册取自 true，占用只取 false，缺失的角色按占用 0 处理。
            var occupancy = _capacity.ListAll(includePlanned: false)
                .GroupBy(row => row.CharacterName, StringComparer.Ordinal)
                .ToDictionary(
                    group => group.Key,
                    group => group.SelectMany(row => row.Lines)
                        .ToDictionary(line => line.Line, line => line.Used, StringComparer.Ordinal),
                    StringComparer.Ordinal);

            var slots = _capacity.ListAll(includePlanned: true)
                .SelectMany(row => row.Lines.Select(line =>
                {
                    var used = occupancy.TryGetValue(row.CharacterName, out var byLine)
                        && byLine.TryGetValue(line.Line, out var value)
                            ? value
                            : 0;
                    return new LauncherSlot(row.CharacterName, line.Line, Math.Max(0, line.Max - used));
                }))
                .ToList();

            // 只有待排的计划能被启动：运行中的已经在占产线，已完成的不需要启动。
            var candidates = _plans
                .ListAll()
                .Where(plan => string.Equals(plan.Status, "pending", StringComparison.OrdinalIgnoreCase))
                .Select(plan => new LauncherCandidate(
                    plan.Id,
                    plan.ProductName ?? "(未命名)",
                    plan.CharacterName,
                    plan.Activity,
                    plan.IskPerHour))
                .ToList();

            var result = LauncherPlanner.Plan(slots, candidates);

            foreach (var assignment in result.Assignments)
            {
                Rows.Add(new LauncherRowViewModel(assignment));
            }

            foreach (var skip in result.Skipped)
            {
                Skipped.Add($"{skip.Candidate.Name}：{skip.Reason}");
            }

            var freeSlots = slots.Sum(slot => slot.Free);
            StatusText = Rows.Count > 0
                ? $"{candidates.Count} 条待排计划，{freeSlots} 条空产线 → 推荐启动 {Rows.Count} 条"
                : candidates.Count == 0
                    ? "没有待排计划。"
                    : $"有 {candidates.Count} 条待排计划，但没有可用产线。";
        }
        catch (InvalidOperationException ex)
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    /// <summary>Start every recommended plan.</summary>
    /// <returns>Number started.</returns>
    /// <remarks>
    /// Failures are listed rather than swallowed: a start can fail because the materials are
    /// short, and the user needs to know which one and why before clicking again.
    /// </remarks>
    public int StartAll()
    {
        if (_start is null)
        {
            StatusText = "启动功能不可用。";
            return 0;
        }

        var started = 0;
        var failures = new List<string>();

        // 从后往前启动：启动会占用产线，先启动末尾的可以保持推荐顺序的解释力。
        foreach (var row in Rows.Reverse().ToList())
        {
            var error = _start(row.PlanId);
            if (error is null)
            {
                started++;
            }
            else
            {
                failures.Add($"{row.Name}：{error}");
            }
        }

        StatusText = failures.Count == 0
            ? $"已启动 {started} 条。"
            : $"已启动 {started} 条，{failures.Count} 条失败：{string.Join("；", failures)}";

        return started;
    }
}
