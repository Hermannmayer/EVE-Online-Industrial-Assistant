using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;
using Eve.Domain.Analytics;

namespace Eve.Presentation.Pulse;

/// <summary>One day of history, ready to plot.</summary>
/// <param name="Day">Day index from the first point.</param>
/// <param name="Price">Average price; null when that day had no price.</param>
/// <param name="Volume">Traded volume.</param>
public readonly record struct PulsePoint(int Day, double? Price, long Volume);

/// <summary>Market pulse page: price/volume history plus the analyzer verdict.</summary>
/// <remarks>
/// <para>
/// The analyzer is <see cref="MarketAnalyzer"/>, whose output was checked against v1
/// across 942 cases with zero differences. Re-deriving trend or volatility here would
/// let the chart and the text disagree, which is the hardest kind of bug for a user
/// to argue with.
/// </para>
/// <para>
/// The chart is drawn in the view; this type only prepares points and text.
/// </para>
/// </remarks>
public sealed partial class PulseViewModel : ViewModelBase
{
    /// <summary>Default region: The Forge (Jita).</summary>
    private const int DefaultRegion = 10000002;

    private readonly IPriceHistoryQuery? _history;
    private readonly IItemQuery? _items;
    private readonly IMoverQuery? _movers;

    /// <summary>Create the page.</summary>
    /// <param name="history">History query; null means unavailable.</param>
    /// <param name="items">Item lookup for names; null means unavailable.</param>
    public PulseViewModel(
        IPriceHistoryQuery? history,
        IItemQuery? items = null,
        IMoverQuery? movers = null)
    {
        _history = history;
        _items = items;
        _movers = movers;
        StatusText = history is null ? "数据库不可用：请检查数据目录" : "就绪";
    }

    /// <summary>The movers board.</summary>
    /// <remarks>
    /// Kept on this page rather than a separate one: "what moved" and "what does its chart
    /// look like" are the same question asked twice, and users jump between them.
    /// </remarks>
    public ObservableCollection<MoverRowViewModel> Movers { get; } = [];

    /// <summary>Explanation shown above the board, or empty when nothing needs saying.</summary>
    /// <remarks>
    /// An empty board has three causes -- no history, stale history, or a quiet market.
    /// Saying which one it is prevents the user from assuming the feature is broken.
    /// </remarks>
    [ObservableProperty]
    public partial string MoverStatus { get; set; } = string.Empty;

    /// <summary>Whether the movers hint should be visible.</summary>
    [ObservableProperty]
    public partial bool HasMoverStatus { get; set; }

    /// <summary>Points to plot.</summary>
    public ObservableCollection<PulsePoint> Points { get; } = [];

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Item type id to inspect.</summary>
    [ObservableProperty]
    public partial string TypeIdInput { get; set; } = "34";

    /// <summary>Resolved item name.</summary>
    [ObservableProperty]
    public partial string ItemName { get; set; } = "—";

    /// <summary>Latest price text.</summary>
    [ObservableProperty]
    public partial string LatestText { get; set; } = "—";

    /// <summary>Change percent text.</summary>
    [ObservableProperty]
    public partial string ChangeText { get; set; } = "—";

    /// <summary>Trend label.</summary>
    [ObservableProperty]
    public partial string TrendText { get; set; } = "—";

    /// <summary>Volatility label and value.</summary>
    [ObservableProperty]
    public partial string VolatilityText { get; set; } = "—";

    /// <summary>Liquidity label.</summary>
    [ObservableProperty]
    public partial string LiquidityText { get; set; } = "—";

    /// <summary>Competition label.</summary>
    [ObservableProperty]
    public partial string CompetitionText { get; set; } = "—";

    private bool _loaded;

    /// <summary>Load once on first display (idempotent).</summary>
    /// <remarks>Side effect: reads mkt and ref.</remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>Reload history for the current item.</summary>
    /// <remarks>Side effect: reads mkt and ref.</remarks>
    [RelayCommand]
    public void Reload()
    {
        Points.Clear();
        RefreshMovers();

        if (_history is null)
        {
            StatusText = "数据库不可用：请检查数据目录";
            return;
        }

        if (!int.TryParse(TypeIdInput.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId)
            || typeId <= 0)
        {
            StatusText = "请输入有效的物品类型 ID（正整数）。";
            return;
        }

        try
        {
            ItemName = _items?.Find(typeId)?.ZhName is { Length: > 0 } name
                ? name
                : $"#{typeId}";

            var history = _history.ListRecent(typeId, DefaultRegion, 60);
            if (history.Count == 0)
            {
                StatusText = $"{ItemName} 没有历史行情数据。";
                ClearStats();
                return;
            }

            for (var i = 0; i < history.Count; i++)
            {
                Points.Add(new PulsePoint(i, history[i].Average, history[i].Volume));
            }

            var analysis = MarketAnalyzer.Analyze(history);
            ApplyAnalysis(analysis);

            StatusText = $"{ItemName} · {history.Count} 天历史";
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    /// <summary>Rebuild the movers board.</summary>
    /// <remarks>Side effect: reads mkt and ref.</remarks>
    private void RefreshMovers()
    {
        Movers.Clear();
        HasMoverStatus = false;
        MoverStatus = string.Empty;

        if (_movers is null)
        {
            return;
        }

        try
        {
            var board = _movers.List();
            foreach (var row in board.Rows)
            {
                Movers.Add(new MoverRowViewModel(row));
            }

            if (board.Rows.Count == 0)
            {
                MoverStatus = board.NewestDate is null
                    ? "还没有行情历史 —— 到设置页点「更新历史（大盘）」拉一次。"
                    : $"最近 {board.StaleDays} 天没有新行情（最新 {board.NewestDate}），"
                        + "榜单算不出来 —— 到设置页点「更新历史（大盘）」。";
                HasMoverStatus = true;
                return;
            }

            if (board.IsStale)
            {
                // The window fell back to the newest day that has data, so say which day
                // the board is actually describing rather than only that it is old.
                var anchor = board.AnchorDate is { Length: > 0 } day ? day : board.NewestDate;
                MoverStatus = $"注意：最新行情是 {anchor}（{board.StaleDays} 天前），"
                    + "榜单按那天的数据计算。";
                HasMoverStatus = true;
            }
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            MoverStatus = "读取异动榜失败：数据库错误。";
            HasMoverStatus = true;
        }
    }

    /// <summary>Copy analyzer output into the display fields.</summary>
    /// <param name="analysis">Analyzer result.</param>
    /// <remarks>
    /// When the analyzer says the data is insufficient, every field stays at its
    /// placeholder: showing a trend computed from two points would be worse than
    /// showing nothing.
    /// </remarks>
    private void ApplyAnalysis(MarketAnalysis analysis)
    {
        if (!analysis.Ok)
        {
            ClearStats();
            StatusText += "（" + (analysis.Reason ?? "数据不足") + "）";
            return;
        }

        LatestText = analysis.LastPrice.ToString("N2", CultureInfo.InvariantCulture);
        ChangeText = analysis.ChangePercent.ToString("+0.00;-0.00;0.00", CultureInfo.InvariantCulture) + "%";
        TrendText = analysis.TrendLabel ?? "—";
        VolatilityText = analysis.VolatilityLabel is null
            ? "—"
            : $"{analysis.VolatilityLabel}（{analysis.VolatilityPercent:0.00}%）";
        LiquidityText = analysis.LiquidityLabel ?? "—";
        CompetitionText = analysis.Competition is null
            ? "—"
            : analysis.Competition.Value.ToString("0.0", CultureInfo.InvariantCulture) + " 单/件";
    }

    private void ClearStats()
    {
        LatestText = "—";
        ChangeText = "—";
        TrendText = "—";
        VolatilityText = "—";
        LiquidityText = "—";
        CompetitionText = "—";
    }

    /// <summary>Whether the exception came from SQLite.</summary>
    /// <param name="exception">Exception.</param>
    /// <returns>True for database failures.</returns>
    /// <remarks>Matched by namespace; Presentation does not reference Sqlite.</remarks>
    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}