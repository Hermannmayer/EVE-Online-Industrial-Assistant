using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Blueprints;

/// <summary>蓝图库页：14 列（与 v1 BlueprintTableModel._HEADERS 一致）。</summary>
/// <remarks>
/// 前 9 列接真数据（图标占位/名称/类型/ME/TE/产物名/制造时间/流程数/蓝图成本）；
/// 材料成本、销售收入、每流程利润、利润率、状态五列依赖 P5 的聚合链路，
/// 当前显示「—」——不填假数据。
/// </remarks>
public sealed partial class BlueprintLibraryViewModel : ViewModelBase
{
    private const int PageSize = 500;

    private readonly IBlueprintLibraryQuery? _query;
    private readonly IBlueprintEconomicsQuery? _economics;
    private readonly Eve.Application.Settings.IAppSettingsStore? _settingsStore;

    /// <summary>创建页面。</summary>
    /// <param name="query">蓝图查询；null 表示数据库不可用。</param>
    /// <param name="economics">经济指标查询；null 表示不可用（成本/收入/利润五列显示「—」）。</param>
    /// <summary>Resolves a pasted blueprint list against the database.</summary>
    public Eve.Application.Queries.IBlueprintPasteQuery? PasteQuery { get; }

    /// <summary>Writes a confirmed import.</summary>
    public Eve.Application.Commands.IBlueprintSyncCommand? SyncCommand { get; }

    /// <summary>Hangar a paste import writes into.</summary>
    /// <remarks>
    /// The library page shows blueprints across all hangars, but an import must target
    /// exactly one: a full sync deletes stored rows the paste does not cover, and doing
    /// that across every hangar at once would be far too destructive.
    /// </remarks>
    [ObservableProperty]
    public partial int SelectedHangarId { get; set; }

    /// <summary>Available hangars for the import target.</summary>
    public ObservableCollection<HangarOption> Hangars { get; } = [];
    public BlueprintLibraryViewModel(
        IBlueprintLibraryQuery? query,
        IBlueprintEconomicsQuery? economics = null,
        Eve.Application.Queries.IBlueprintPasteQuery? pasteQuery = null,
        Eve.Application.Commands.IBlueprintSyncCommand? syncCommand = null,
        Eve.Application.Commands.IBlueprintEditCommand? editCommand = null,
        Eve.Application.Settings.IAppSettingsStore? settingsStore = null)
    {
        _query = query;
        _edit = editCommand;
        _settingsStore = settingsStore;
        _economics = economics;
        PasteQuery = pasteQuery;
        SyncCommand = syncCommand;
        if (query is null)
        {
            StatusText = "数据库不可用：请检查数据目录下的 user.db / reference.db / blueprint.db";
        }
        else
        {
            StatusText = "就绪";
        }
    }

    /// <summary>是否已做过首次加载。</summary>
    private bool _loaded;

    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>
    /// 副作用：读 ref / bp / mkt 三库。
    /// **构造时查库会让启动串行跑完所有页面** —— 这个页面尤其重：
    /// 实测它的 DataGrid 首帧就要 403ms（1,368 行 × 14 列）。
    /// 上一轮做懒加载时漏了它，由并行任务 perf-verify 复查发现。
    /// </remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>蓝图行。</summary>

    /// <summary>Blueprint type filter, mirroring v1's four choices.</summary>
    /// <remarks>
    /// Reaction formulas are their own kind: they are neither an original nor a copy, and a
    /// paste of the blueprint hangar mixes them in. v1 gives them a separate entry for that
    /// reason, and filtering them as "copy" would mislabel them.
    /// </remarks>
    [ObservableProperty]
    public partial string TypeFilter { get; set; } = "全部";

    /// <summary>Tech level filter, matching v1 (全部 / T1 / T2 / T3).</summary>
    [ObservableProperty]
    public partial string TechFilter { get; set; } = "全部";

    /// <summary>Free-text search over names, product name and type id.</summary>
    /// <remarks>
    /// Matches the same fields v1 searches. Searching only the blueprint name would miss the
    /// common case of remembering what the blueprint *makes*, not what it is called.
    /// </remarks>
    [ObservableProperty]
    public partial string SearchText { get; set; } = string.Empty;

    /// <summary>Choices for <see cref="TypeFilter"/>.</summary>
    public IReadOnlyList<string> TypeFilters { get; } = ["全部", "蓝图原图", "蓝图拷贝", "反应公式"];

    /// <summary>Choices for <see cref="TechFilter"/>.</summary>
    public IReadOnlyList<string> TechFilters { get; } = ["全部", "T1", "T2", "T3"];

    /// <summary>Rows before filtering, kept so a filter change needs no database round trip.</summary>
    private readonly List<BlueprintRowViewModel> _allRows = [];

    private readonly Eve.Application.Commands.IBlueprintEditCommand? _edit;

    /// <summary>Rows currently selected, for the context menu.</summary>
    public IReadOnlyList<BlueprintRowViewModel> SelectedRows { get; set; } = [];
    public ObservableCollection<BlueprintRowViewModel> Rows { get; } = [];

    /// <summary>状态栏。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>重新载入。</summary>
    /// <remarks>副作用：清空并重建 <see cref="Rows"/>。</remarks>
    [RelayCommand]
    public void Reload()
    {
        if (_query is null)
        {
            return;
        }

        try
        {
            var rows = _query.ListAll();

            // 经济指标是独立查询：它失败不该让整张蓝图表空掉，退化成「—」并提示。
            var economics = EmptyEconomics;
            string? economicsError = null;
            if (_economics is not null && rows.Count > 0)
            {
                try
                {
                    // 价格来源来自设置，不再写死默认。
                    // 用户在工业页或本页改了取价枢纽/倍率，这里必须跟着变 ——
                    // 两份不同的价格口径会让「蓝图页说亏、计划页说赚」。
                    var settings = _settingsStore?.Load().EffectivePriceSettings
                        ?? PriceSettings.Default;

                    economics = _economics.Compute(
                        rows.Select(r => r.BlueprintTypeId).Distinct(),
                        settings);
                }
                catch (Exception ex) when (IsDatabaseFailure(ex))
                {
                    economicsError = "经济指标读取失败：" + ex.Message;
                }
            }

            _allRows.Clear();
            Rows.Clear();
            // Keep every row: the page size only limits what is shown. Truncating here
            // would silently make the filters search just the first 500 of 1368.
            foreach (var row in rows)
            {
                economics.TryGetValue(row.BlueprintTypeId, out var metric);
                _allRows.Add(new BlueprintRowViewModel(row, metric));
            }

            var bpo = rows.Count(r => r.IsBpo);
            var withMargin = economics.Values.Count(v => v.MarginPercent is not null);
            StatusText = economicsError
                ?? string.Create(
                    CultureInfo.InvariantCulture,
                    $"共 {rows.Count} 条蓝图（14 列）· BPO {bpo} / BPC {rows.Count - bpo} · {withMargin} 种可算利润率 · 显示前 {Math.Min(rows.Count, PageSize)} 条");

            RefreshHangars();
            ApplyFilter();
        }
        catch (InvalidOperationException ex)
        {
            _allRows.Clear();
            Rows.Clear();
            StatusText = "载入失败：" + ex.Message;
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            Rows.Clear();
            StatusText = "数据库查询失败：" + ex.Message;
        }
    }

/// <summary>Re-apply the three filters over the loaded rows.</summary>
    /// <remarks>
    /// Filters the in-memory list rather than re-querying: v1 does the same, and a filter
    /// click should not wait on SQLite. The full set is kept in
    /// <see cref="_allRows"/> so changing a filter back restores everything.
    /// </remarks>
    /// <summary>Delete the selected blueprint rows.</summary>
    /// <remarks>Side effect: writes user.user_blueprints and clears plan bindings.</remarks>
    public void DeleteSelected()
    {
        if (_edit is null)
        {
            StatusText = "删除不可用：写路径未就绪。";
            return;
        }

        if (SelectedRows.Count == 0)
        {
            StatusText = "请先在表格里选中要删除的蓝图。";
            return;
        }

        var result = _edit.Delete(SelectedRows.Select(row => row.Id).ToList());
        StatusText = result.Message ?? (result.Ok ? "已删除" : "删除失败");
        if (result.Ok)
        {
            Reload();
        }
    }

    /// <summary>Change the ME/TE level of the selected rows.</summary>
    /// <param name="meLevel">Material efficiency, 0-10.</param>
    /// <param name="teLevel">Time efficiency, 0-20.</param>
    /// <remarks>Side effect: writes user.user_blueprints, then reloads.</remarks>
    public void SetSelectedLevels(int meLevel, int teLevel)
    {
        if (_edit is null || SelectedRows.Count == 0)
        {
            StatusText = _edit is null ? "编辑不可用：写路径未就绪。" : "请先选中蓝图。";
            return;
        }

        var result = _edit.SetLevels(SelectedRows.Select(row => row.Id).ToList(), meLevel, teLevel);
        StatusText = result.Message ?? (result.Ok ? "已更新" : "更新失败");
        if (result.Ok)
        {
            Reload();
        }
    }

    /// <summary>Move the selected rows to another hangar.</summary>
    /// <param name="hangarId">Destination hangar.</param>
    /// <remarks>Side effect: writes user.user_blueprints, then reloads.</remarks>
    public void MoveSelectedTo(long hangarId)
    {
        if (_edit is null || SelectedRows.Count == 0)
        {
            StatusText = _edit is null ? "移动不可用：写路径未就绪。" : "请先选中蓝图。";
            return;
        }

        var result = _edit.MoveToHangar(SelectedRows.Select(row => row.Id).ToList(), hangarId);
        StatusText = result.Message ?? (result.Ok ? "已移动" : "移动失败");
        if (result.Ok)
        {
            Reload();
        }
    }
    public void ApplyFilter()
    {
        IEnumerable<BlueprintRowViewModel> rows = _allRows;

        rows = TypeFilter switch
        {
            "蓝图原图" => rows.Where(row => row.IsBpo && !row.IsReaction),
            "蓝图拷贝" => rows.Where(row => !row.IsBpo && !row.IsReaction),
            "反应公式" => rows.Where(row => row.IsReaction),
            _ => rows,
        };

        if (TechFilter.Length == 2 && TechFilter[0] == 'T'
            && int.TryParse(TechFilter.AsSpan(1), out var tech))
        {
            rows = rows.Where(row => row.TechLevel == tech);
        }

        var search = SearchText.Trim();
        if (search.Length > 0)
        {
            rows = rows.Where(row => row.Matches(search));
        }

        Rows.Clear();
        foreach (var row in rows.Take(PageSize))
        {
            Rows.Add(row);
        }

        StatusText = $"共 {Rows.Count} 条（已筛）· 全部 {_allRows.Count} 条";
    }

    partial void OnTypeFilterChanged(string value) => ApplyFilter();

    partial void OnTechFilterChanged(string value) => ApplyFilter();

    partial void OnSearchTextChanged(string value) => ApplyFilter();

    /// <summary>Rebuild the hangar list from the loaded blueprints.</summary>
    /// <remarks>
    /// Derived from the rows rather than a separate query: the list only exists to pick an
    /// import target, and every hangar holding a blueprint already appears here.
    /// </remarks>
    private void RefreshHangars()
    {
        var previous = SelectedHangarId;
        Hangars.Clear();

        var seen = new HashSet<int>();
        // From the full set, not the filtered view: switching a filter must not make a
        // hangar disappear from the import target list.
        foreach (var row in _allRows)
        {
            if (row.HangarId <= 0 || !seen.Add(row.HangarId))
            {
                continue;
            }

            Hangars.Add(new HangarOption(row.HangarId, row.HangarName));
        }

        if (Hangars.Count == 0)
        {
            return;
        }

        // Keep the previous choice when it still exists; otherwise the largest hangar, which
        // is where a paste import almost always belongs.
        SelectedHangarId = Hangars.Any(h => h.Id == previous)
            ? previous
            : Hangars.OrderByDescending(h => _allRows.Count(r => r.HangarId == h.Id)).First().Id;
    }


    private static readonly IReadOnlyDictionary<int, BlueprintEconomics> EmptyEconomics =
        new Dictionary<int, BlueprintEconomics>();

    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}

/// <summary>蓝图表的 14 列显示文本。</summary>
public sealed class BlueprintRowViewModel
{
    private readonly BlueprintRow _source;
    private readonly BlueprintEconomics _economics;

    /// <summary>从查询行构造。</summary>
    /// <param name="source">查询行。</param>
    /// <param name="economics">经济指标；缺省时相关列显示「—」。</param>
    public BlueprintRowViewModel(BlueprintRow source, BlueprintEconomics economics = default)
    {
        ArgumentNullException.ThrowIfNull(source);
        _source = source;
        _economics = economics;
    }

    /// <summary>产物类型 ID。</summary>
    public int? ProductTypeId => _source.ProductTypeId;

    /// <summary>第 0 列：图标。</summary>
    public static string IconText => "—";

    /// <summary>第 1 列：名称。</summary>
    public string Name => _source.Name ?? $"(未知蓝图 {_source.BlueprintTypeId})";

    /// <summary>第 2 列：类型（BPO 原图 / BPC 拷贝）。</summary>
    public string TypeText => _source.IsBpo ? "BPO 原图" : "BPC 拷贝";

    /// <summary>第 3 列：材料等级。</summary>
    public string MeLevelText => _source.MeLevel.ToString(CultureInfo.InvariantCulture);

    /// <summary>第 4 列：时间等级。</summary>
    public string TeLevelText => _source.TeLevel.ToString(CultureInfo.InvariantCulture);

    /// <summary>第 5 列：产物名称。</summary>
    public string ProductName => _source.ProductName ?? "—";

    /// <summary>第 6 列：制造时间。</summary>
    public string CraftTimeText => _source.CraftTimeSeconds is null
        ? "—"
        : TimeSpan.FromSeconds(_source.CraftTimeSeconds.Value).ToString(@"d\.hh\:mm", CultureInfo.InvariantCulture);

    /// <summary>第 7 列：流程数量。BPO 的 runs=0 表示无限，显示「∞」。</summary>
    public string RunsText => _source.IsBpo && _source.RunsLeft == 0
        ? "∞"
        : _source.RunsLeft.ToString("#,##0", CultureInfo.InvariantCulture);

    /// <summary>第 8 列：材料成本 = Σ(材料量 × 材料单价 × 倍率)。</summary>
    public string MaterialCostText => FormatIsk(_economics.MaterialCost);

    /// <summary>第 9 列：销售收入 = 产物单价 × 倍率 × 单轮产出。</summary>
    public string RevenueText => FormatIsk(_economics.Revenue);

    /// <summary>第 10 列：每流程利润 = 收入 − 成本（任一缺失则「—」）。</summary>
    public string ProfitPerRunText => _economics.MaterialCost is { } cost && _economics.Revenue is { } revenue
        ? FormatIsk(revenue - cost)
        : "—";

    /// <summary>第 11 列：利润率 = (收入 − 成本) / 成本 × 100。</summary>
    public string MarginText => _economics.MarginPercent is null
        ? "—"
        : _economics.MarginPercent.Value.ToString("0.##", CultureInfo.InvariantCulture) + "%";

    /// <summary>第 12 列：状态（待 P5）。</summary>
    public string Status => string.IsNullOrWhiteSpace(_source.Status) ? "—" : _source.Status!;

    /// <summary>第 13 列：蓝图成本。</summary>
    public string BlueprintCostText => FormatIsk(_source.BlueprintCost);

    /// <summary>机库来源（v1 十四列里没有独立列，列表需要能区分）。</summary>

    /// <summary>Row primary key, needed by the edit commands.</summary>
    public long Id => _source.Id;

    /// <summary>Blueprint type id, needed by the search and the import.</summary>
    public int BlueprintTypeId => _source.BlueprintTypeId;

    /// <summary>True for an original blueprint.</summary>
    public bool IsBpo => _source.IsBpo;

    /// <summary>True for a reaction formula, which is neither an original nor a copy.</summary>
    public bool IsReaction => _source.IsReaction;

    /// <summary>Tech tier: 1, 2 or 3.</summary>
    public int TechLevel => _source.TechLevel;

    /// <summary>Whether this row matches a free-text search.</summary>
    /// <param name="search">Text to look for.</param>
    /// <returns>True on a case-insensitive match of any searchable field.</returns>
    /// <remarks>
    /// Includes the product name and the type id: users often remember what a blueprint
    /// makes, or its id, rather than its own name.
    /// </remarks>
    public bool Matches(string search)
    {
        if (string.IsNullOrWhiteSpace(search))
        {
            return true;
        }

        if ((Name?.Contains(search, StringComparison.OrdinalIgnoreCase) ?? false)
            || (ProductName?.Contains(search, StringComparison.OrdinalIgnoreCase) ?? false))
        {
            return true;
        }

        return BlueprintTypeId.ToString(CultureInfo.InvariantCulture).Contains(search, StringComparison.Ordinal);
    }
    public string HangarName => _source.HangarName ?? "—";

    /// <summary>Hangar id, used as the paste-import target.</summary>
    public int HangarId => _source.HangarId;

    // ── 排序用数值属性 ────────────────────────────────────────
    // 上面那些 *Text 是格式化后的字符串（带千分位），供显示。
    // DataGrid 若直接绑它们，排序会按字典序 —— 「9,000」排在「10,000」之后。
    // 这几列必须用下列数值属性做 SortMemberPath。
    //
    // 缺失值统一用 double.MinValue：排序时「无数据」沉到最底，
    // 而不是混在中间（用 0 会让「没算出来」与「真的是 0」分不清）。

    /// <summary>第 8 列的排序值：材料成本。</summary>
    public double MaterialCostValue => _economics.MaterialCost ?? double.MinValue;

    /// <summary>第 9 列的排序值：销售收入。</summary>
    public double RevenueValue => _economics.Revenue ?? double.MinValue;

    /// <summary>第 10 列的排序值：每流程利润。</summary>
    public double ProfitPerRunValue
        => _economics.MaterialCost is { } cost && _economics.Revenue is { } revenue
            ? revenue - cost
            : double.MinValue;

    /// <summary>第 11 列的排序值：利润率。</summary>
    public double MarginValue => _economics.MarginPercent ?? double.MinValue;

    /// <summary>第 13 列的排序值：蓝图成本。</summary>
    public double BlueprintCostValue => _source.BlueprintCost ?? double.MinValue;

    /// <summary>第 4 列的排序值：材料等级。</summary>
    public int MeLevelValue => _source.MeLevel;

    /// <summary>第 5 列的排序值：时间等级。</summary>
    public int TeLevelValue => _source.TeLevel;

    /// <summary>第 7 列的排序值：流程数量。BPO 的 runs=0 表示无限，排序时当最大值。</summary>
    public long RunsValue => _source.IsBpo && _source.RunsLeft == 0 ? long.MaxValue : _source.RunsLeft;


    private static string FormatIsk(double? value)
        => value is null || Math.Abs(value.Value) < 0.005
            ? "—"
            : value.Value.ToString("#,##0", CultureInfo.InvariantCulture);

}

/// <summary>A hangar the import can target.</summary>
/// <param name="Id">Hangar id.</param>
/// <param name="Name">Display name.</param>
public sealed record HangarOption(int Id, string Name)
{
    /// <inheritdoc />
    public override string ToString() => Name;
}
