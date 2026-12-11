using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application;
using Eve.Application.Capacity;
using Eve.Application.Commands;
using Eve.Application.Queries;
using Eve.Domain.Capacity;

namespace Eve.Presentation.Dialogs;

/// <summary>One recommended start (kept for compatibility with existing callers/tests).</summary>
public sealed record LauncherRowViewModel(LauncherAssignment Assignment)
{
    public string Name => Assignment.Name;
    public string Character => Assignment.Character;
    public string LineLabel => CapacityLine.Label(Assignment.Line);
    public string IskPerHourText => Assignment.IskPerHour.ToString("N0", CultureInfo.CurrentCulture) + " ISK/h";
    public long PlanId => Assignment.PlanId;
}

/// <summary>Per-character manufacturing / research / reaction capacity summary.</summary>
public sealed record CharacterCapacitySummaryViewModel(
    string CharacterName,
    int MfgUsed,
    int MfgMax,
    int SciUsed,
    int SciMax,
    int ReactUsed,
    int ReactMax)
{
    public double MfgRatio => MfgMax > 0 ? Math.Min(100.0, (double)MfgUsed / MfgMax * 100.0) : 0;
    public double SciRatio => SciMax > 0 ? Math.Min(100.0, (double)SciUsed / SciMax * 100.0) : 0;
    public double ReactRatio => ReactMax > 0 ? Math.Min(100.0, (double)ReactUsed / ReactMax * 100.0) : 0;
    public string MfgText => $"{MfgUsed}/{MfgMax}";
    public string SciText => $"{SciUsed}/{SciMax}";
    public string ReactText => $"{ReactUsed}/{ReactMax}";
}

/// <summary>One 68px production line card in the launcher window.</summary>
public sealed partial class LauncherCardViewModel : ObservableObject
{
    public required long PlanId { get; init; }
    public required int ProductTypeId { get; init; }
    public required string Name { get; init; }
    public required bool HasIndent { get; init; }
    public required string StatusCategory { get; init; }
    public required string StatusBadge { get; init; }
    public required string StatusTooltip { get; init; }
    public required string MetaLine { get; init; }
    public required string ActionKind { get; init; }
    public string BlockedLabel { get; init; } = "不可用";
    public string BlueprintText { get; init; } = "—";
    public string Facility { get; init; } = "—";
    public string DurationText { get; init; } = "—";
    public string Notes { get; init; } = string.Empty;
    public IReadOnlyList<string> AvailableCharacters { get; init; } = [];

    [ObservableProperty]
    public partial string SelectedCharacter { get; set; } = string.Empty;

    public bool IsStartAction => ActionKind == "start";
    public bool IsCompleteAction => ActionKind == "complete";
    public bool IsBlockedAction => ActionKind == "blocked";
}

/// <summary>The line launcher: which pending/running/ready plans can be acted on.</summary>
public sealed partial class LauncherViewModel : ViewModelBase
{
    private readonly ICharCapacityQuery? _capacity;
    private readonly IPlanQuery? _plans;
    private readonly Func<long, string?>? _start;
    private readonly IPlanExecutionCommand? _execution;
    private readonly IChangeFeed? _changeFeed;
    private readonly List<LauncherCardViewModel> _allCards = [];

    public LauncherViewModel(
        ICharCapacityQuery? capacity,
        IPlanQuery? plans,
        Func<long, string?>? start,
        IPlanExecutionCommand? execution = null,
        IChangeFeed? changeFeed = null)
    {
        _capacity = capacity;
        _plans = plans;
        _start = start;
        _execution = execution;
        _changeFeed = changeFeed;
        Reload();
    }

    public ObservableCollection<LauncherRowViewModel> Rows { get; } = [];
    public ObservableCollection<string> Skipped { get; } = [];
    public ObservableCollection<CharacterCapacitySummaryViewModel> CharacterCapacities { get; } = [];
    public ObservableCollection<LauncherCardViewModel> FilteredCards { get; } = [];
    public ObservableCollection<string> CharacterFilters { get; } = ["全部角色"];
    public IReadOnlyList<string> StatusFilters { get; } = ["全部状态", "可启动", "运行中", "待下线", "已阻塞"];

    [ObservableProperty]
    public partial string SelectedCharacterFilter { get; set; } = "全部角色";

    [ObservableProperty]
    public partial string SelectedStatusFilter { get; set; } = "全部状态";

    [ObservableProperty]
    public partial string FilterSummaryText { get; set; } = string.Empty;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(OccupancyToggleGlyph))]
    public partial bool IsOccupancyExpanded { get; set; }

    public string OccupancyToggleGlyph => IsOccupancyExpanded ? "−" : "+";

    [ObservableProperty]
    public partial string OccupancySummaryText { get; set; } = string.Empty;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasSelectedCard))]
    public partial LauncherCardViewModel? SelectedCard { get; set; }

    public bool HasSelectedCard => SelectedCard is not null;

    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    partial void OnSelectedCharacterFilterChanged(string value) => ApplyFilter();
    partial void OnSelectedStatusFilterChanged(string value) => ApplyFilter();

    [RelayCommand]
    private void ToggleOccupancy() => IsOccupancyExpanded = !IsOccupancyExpanded;

    [RelayCommand]
    public void Reload()
    {
        Rows.Clear();
        Skipped.Clear();
        CharacterCapacities.Clear();
        _allCards.Clear();

        if (_capacity is null || _plans is null)
        {
            StatusText = "产线数据不可用：数据库未就绪。";
            ApplyFilter();
            return;
        }

        try
        {
            var occupancy = _capacity.ListAll(includePlanned: false)
                .GroupBy(row => row.CharacterName, StringComparer.Ordinal)
                .ToDictionary(
                    group => group.Key,
                    group => group.SelectMany(row => row.Lines)
                        .ToDictionary(line => line.Line, line => line.Used, StringComparer.Ordinal),
                    StringComparer.Ordinal);

            var allCapRows = _capacity.ListAll(includePlanned: true);
            var charNames = new List<string>();
            var slots = new List<LauncherSlot>();

            foreach (var row in allCapRows)
            {
                charNames.Add(row.CharacterName);
                var byLine = occupancy.TryGetValue(row.CharacterName, out var dict) ? dict : null;

                var mfgLine = row.Lines.FirstOrDefault(l => string.Equals(l.Line, "manufacturing", StringComparison.OrdinalIgnoreCase));
                var sciLine = row.Lines.FirstOrDefault(l => string.Equals(l.Line, "research", StringComparison.OrdinalIgnoreCase)
                    || string.Equals(l.Line, "science", StringComparison.OrdinalIgnoreCase));
                var reactLine = row.Lines.FirstOrDefault(l => string.Equals(l.Line, "reaction", StringComparison.OrdinalIgnoreCase));

                int UsedOf(string key) => byLine is not null && byLine.TryGetValue(key, out var v) ? v : 0;

                CharacterCapacities.Add(new CharacterCapacitySummaryViewModel(
                    row.CharacterName,
                    UsedOf("manufacturing"), mfgLine?.Max ?? 0,
                    UsedOf("research") + UsedOf("science"), sciLine?.Max ?? 0,
                    UsedOf("reaction"), reactLine?.Max ?? 0));

                foreach (var line in row.Lines)
                {
                    slots.Add(new LauncherSlot(row.CharacterName, line.Line, Math.Max(0, line.Max - UsedOf(line.Line))));
                }
            }

            CharacterFilters.Clear();
            CharacterFilters.Add("全部角色");
            foreach (var name in charNames.Distinct(StringComparer.Ordinal))
            {
                CharacterFilters.Add(name);
            }

            if (!CharacterFilters.Contains(SelectedCharacterFilter))
            {
                SelectedCharacterFilter = "全部角色";
            }

            var totalMfgUsed = CharacterCapacities.Sum(c => c.MfgUsed);
            var totalMfgMax = CharacterCapacities.Sum(c => c.MfgMax);
            OccupancySummaryText = CharacterCapacities.Count == 0
                ? "无已配置角色"
                : $"{CharacterCapacities.Count} 角色 · 制造 {totalMfgUsed}/{totalMfgMax}";

            var allPlans = _plans.ListAll();
            var candidates = allPlans
                .Where(plan => string.Equals(plan.Status, "pending", StringComparison.OrdinalIgnoreCase))
                .Select(plan => new LauncherCandidate(
                    plan.Id,
                    plan.ProductName ?? "(未命名)",
                    plan.CharacterName,
                    plan.Activity,
                    plan.IskPerHour))
                .ToList();

            var result = LauncherPlanner.Plan(slots, candidates);
            var assignedIds = new HashSet<long>();
            foreach (var assignment in result.Assignments)
            {
                Rows.Add(new LauncherRowViewModel(assignment));
                assignedIds.Add(assignment.PlanId);
            }

            var skipReasons = result.Skipped.ToDictionary(s => s.Candidate.PlanId, s => s.Reason);
            foreach (var skip in result.Skipped)
            {
                Skipped.Add($"{skip.Candidate.Name}：{skip.Reason}");
            }

            foreach (var plan in allPlans.Where(p => !string.Equals(p.Status, "completed", StringComparison.OrdinalIgnoreCase)))
            {
                var card = BuildCard(plan, assignedIds, skipReasons, charNames);
                _allCards.Add(card);
            }

            ApplyFilter();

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
            ApplyFilter();
        }
    }

    private static LauncherCardViewModel BuildCard(
        PlanListRow plan,
        HashSet<long> assignedIds,
        Dictionary<long, string> skipReasons,
        List<string> charNames)
    {
        var status = plan.Status?.ToLowerInvariant() ?? "pending";
        var duration = FormatDuration(plan.CalculatedTime);
        var bpText = plan.BlueprintTypeId is { } bpId ? $"BP #{bpId}" : "未绑蓝图";
        var meta = $"{plan.Runs} 轮 × {plan.Parallels} 线 · ME{plan.MeLevel}/TE{plan.TeLevel} · {bpText} · {duration}";

        string category;
        string badge;
        string tooltip;
        string actionKind;
        string blockedLabel = "不可用";

        if (status == "ready")
        {
            category = "待下线";
            badge = "待下线";
            tooltip = "产线已完成，可点击下线。";
            actionKind = "complete";
        }
        else if (status is "running" or "in_progress")
        {
            category = "运行中";
            badge = "运行中";
            tooltip = "当前正在制造/研究中。";
            actionKind = "complete";
        }
        else if (!plan.MaterialsReady)
        {
            category = "已阻塞";
            badge = "缺料";
            tooltip = "机库材料不足，请先备料或补齐。";
            actionKind = "blocked";
            blockedLabel = "缺料";
        }
        else if (skipReasons.TryGetValue(plan.Id, out var reason) && !assignedIds.Contains(plan.Id))
        {
            category = "已阻塞";
            badge = "无空线";
            tooltip = reason;
            actionKind = "blocked";
            blockedLabel = "无空线";
        }
        else
        {
            category = "可启动";
            badge = "可启动";
            tooltip = "材料与产线均就绪。";
            actionKind = "start";
        }

        var defaultChar = !string.IsNullOrWhiteSpace(plan.CharacterName)
            ? plan.CharacterName
            : charNames.FirstOrDefault() ?? "默认角色";
        var charChoices = charNames.Count > 0 ? charNames : [defaultChar];

        return new LauncherCardViewModel
        {
            PlanId = plan.Id,
            ProductTypeId = plan.ProductTypeId,
            Name = plan.ProductName ?? "(未命名)",
            HasIndent = plan.SubLevel > 0,
            StatusCategory = category,
            StatusBadge = badge,
            StatusTooltip = tooltip,
            MetaLine = meta,
            ActionKind = actionKind,
            BlockedLabel = blockedLabel,
            BlueprintText = bpText,
            Facility = string.IsNullOrWhiteSpace(plan.Facility) ? "默认设施" : plan.Facility,
            DurationText = duration,
            Notes = plan.Notes ?? string.Empty,
            AvailableCharacters = charChoices,
            SelectedCharacter = defaultChar,
        };
    }

    private void ApplyFilter()
    {
        FilteredCards.Clear();
        foreach (var card in _allCards)
        {
            if (SelectedCharacterFilter != "全部角色"
                && !string.Equals(card.SelectedCharacter, SelectedCharacterFilter, StringComparison.Ordinal))
            {
                continue;
            }

            if (SelectedStatusFilter != "全部状态"
                && !string.Equals(card.StatusCategory, SelectedStatusFilter, StringComparison.Ordinal))
            {
                continue;
            }

            FilteredCards.Add(card);
        }

        FilterSummaryText = $"显示 {FilteredCards.Count} / {_allCards.Count} 条";
    }

    [RelayCommand]
    public void StartCard(LauncherCardViewModel? card)
    {
        if (card is null)
        {
            return;
        }

        string? error = null;
        if (_start is not null)
        {
            error = _start(card.PlanId);
        }
        else if (_execution is not null)
        {
            var res = _execution.Start(card.PlanId);
            error = res.Ok ? null : res.Message;
        }
        else
        {
            StatusText = "启动功能不可用。";
            return;
        }

        if (error is null)
        {
            _changeFeed?.Publish(ChangeTopic.Plans);
            Reload();
            StatusText = $"已启动：{card.Name}";
        }
        else
        {
            StatusText = $"启动失败（{card.Name}）：{error}";
        }
    }

    [RelayCommand]
    public void CompleteCard(LauncherCardViewModel? card)
    {
        if (card is null || _execution is null)
        {
            StatusText = "下线功能不可用。";
            return;
        }

        var res = _execution.Complete(card.PlanId);
        if (res.Ok)
        {
            _changeFeed?.Publish(ChangeTopic.Plans);
            Reload();
            StatusText = $"已下线：{card.Name}";
        }
        else
        {
            StatusText = $"下线失败（{card.Name}）：{res.Message}";
        }
    }

    /// <summary>Start every recommended plan.</summary>
    public int StartAll()
    {
        if (_start is null)
        {
            StatusText = "启动功能不可用。";
            return 0;
        }

        var started = 0;
        var failures = new List<string>();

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

        if (started > 0)
        {
            _changeFeed?.Publish(ChangeTopic.Plans);
            Reload();
        }

        StatusText = failures.Count == 0
            ? $"已启动 {started} 条。"
            : $"已启动 {started} 条，{failures.Count} 条失败：{string.Join("；", failures)}";

        return started;
    }

    private static string FormatDuration(double seconds)
    {
        if (seconds <= 0)
        {
            return "—";
        }

        var ts = TimeSpan.FromSeconds(seconds);
        return ts.TotalDays >= 1
            ? $"{(int)ts.TotalDays}d {ts.Hours}h"
            : ts.TotalHours >= 1
                ? $"{(int)ts.TotalHours}h {ts.Minutes}m"
                : $"{ts.Minutes}m";
    }
}
