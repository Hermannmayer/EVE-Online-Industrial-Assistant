using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Assets;
using Eve.Application.Commands;
using Eve.Application.Esi;
using Eve.Application.Queries;
using Eve.Domain.Market;
using Eve.Domain.Planning;

namespace Eve.Presentation.Inventory;

/// <summary>库存页：10 列（与 v1 InvTableModel._HEADERS 一致）。</summary>
/// <remarks>
/// 当前只实现了 v1 十列里的前四列（图标/名称/库存数量/单个成本记录）加上机库列，
/// 其余六列（规划占用/规划剩余/缺口/占用资金/按卖单总价值/估值可信）依赖计划聚合
/// 与市场估值，等 P5 计划链路打通后再接。**不填假数据**，缺的列显示「—」。
/// </remarks>
public sealed partial class InventoryViewModel : ViewModelBase
{
    private const int DefaultHubRegion = 10000002;


    /// <summary>Row the context menu acts on.</summary>
    [ObservableProperty]
    public partial InventoryRowViewModel? ContextRow { get; set; }

    /// <summary>Rows currently selected in the grid.</summary>
    public IReadOnlyList<InventoryRowViewModel> SelectedRows { get; set; } = [];

    /// <summary>Fill the toolbar entry boxes so the user can edit this row's quantity.</summary>
    /// <param name="row">Row to edit.</param>
    /// <remarks>
    /// Reuses the existing entry row instead of adding a second dialog: the toolbar already
    /// has hangar/type/quantity boxes, and a separate dialog would duplicate the validation.
    /// </remarks>
    public void BeginQuantityEdit(InventoryRowViewModel row)
    {
        ContextRow = row;
        EditTypeId = row.TypeId.ToString(CultureInfo.InvariantCulture);
        EditQuantity = row.Quantity.ToString(CultureInfo.InvariantCulture);
        StatusText = $"已填入「{row.Name}」，改数量后点「录入」覆盖。";
    }

    /// <summary>Delete every selected row.</summary>
    /// <remarks>Side effect: writes user.inventory_items, then reloads.</remarks>
    public void DeleteSelected()
    {
        if (_command is null)
        {
            StatusText = "删除不可用：写路径未就绪。";
            return;
        }

        if (SelectedRows.Count == 0)
        {
            StatusText = "请先在表格里选中要删除的行。";
            return;
        }

        var removed = 0;
        foreach (var row in SelectedRows)
        {
            if (_command.RemoveItem(row.RowId).Ok)
            {
                removed++;
            }
        }

        StatusText = $"已删除 {removed} 行";
        Reload();
    }

    /// <summary>Selected item names, one per line.</summary>
    /// <returns>Clipboard text; empty when nothing is selected.</returns>
    public string SelectedNamesText()
        => string.Join(Environment.NewLine, SelectedRows.Select(row => row.Name));
    /// <summary>Hangar the page is scoped to.</summary>
    /// <remarks>
    /// v1 scopes this whole page by hangar: picking one reloads the item table. v2
    /// originally showed every hangar at once with a hangar column, which makes it
    /// impossible to focus on one hangar or to act on it as a unit.
    /// </remarks>
    [ObservableProperty]
    public partial long SelectedHangarId { get; set; }

    /// <summary>Hangars offered by the selector.</summary>
    public ObservableCollection<HangarChoice> Hangars { get; } = [];

    private readonly IInventoryQuery? _query;
    private readonly IPlannedUsageQuery? _plannedUsage;
    private readonly IMarketValuationQuery? _valuation;
    private readonly IAssetSyncService? _assetSync;
    private readonly IInventoryCommand? _command;
    private readonly IInventoryImportService? _import;

    /// <summary>创建页面。</summary>
    /// <param name="query">库存查询；null 表示数据库不可用。</param>
    /// <param name="plannedUsage">规划占用查询；null 表示不可用（该三列显示「—」）。</param>
    /// <param name="valuation">市场估值查询；null 表示不可用（估值两列显示「—」）。</param>
    public InventoryViewModel(
        IInventoryQuery? query,
        IPlannedUsageQuery? plannedUsage = null,
        IMarketValuationQuery? valuation = null,
        IAssetSyncService? assetSync = null,
        IInventoryCommand? command = null,
        IInventoryImportService? import = null)
    {
        _query = query;
        _plannedUsage = plannedUsage;
        _valuation = valuation;
        _assetSync = assetSync;
        _command = command;
        _import = import;
        if (query is null)
        {
            StatusText = "数据库不可用：请检查数据目录下的 user.db / reference.db";
        }
        else
        {
            StatusText = "就绪";
        }
    }


    /// <summary>Whether a clipboard import adds to the stored counts or replaces them.</summary>
    /// <remarks>
    /// Defaults to incremental because that is what the game paste usually means: the
    /// hangar grew since last time. Full replace is for reconciling after selling, and it
    /// can clear rows, so it is a deliberate choice rather than the default.
    /// </remarks>
    [ObservableProperty]
    public partial bool IsIncrementalImport { get; set; } = true;

    /// <summary>Import the in-game inventory clipboard into the selected hangar.</summary>
    /// <param name="raw">Clipboard text supplied by the view.</param>
    /// <returns>Nothing; the result is reported through the status line.</returns>
    /// <remarks>Side effect: writes user.inventory_items, then reloads.</remarks>
    public void ImportClipboard(string? raw)
    {
        if (_import is null)
        {
            StatusText = "导入不可用：写路径未就绪。";
            return;
        }

        if (SelectedHangarId <= 0)
        {
            StatusText = "请先选择机库再导入。";
            return;
        }

        try
        {
            var result = _import.Import(SelectedHangarId, raw, IsIncrementalImport);
            StatusText = result.Message;
            if (result.Unresolved.Count > 0)
            {
                // Named, not counted: the user has to know which line failed to place.
                StatusText += " · " + string.Join("、", result.Unresolved.Take(5));
            }

            Reload();
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "导入失败：数据库错误。";
        }
    }

    /// <summary>是否已做过首次加载。</summary>
    private bool _loaded;

    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>副作用：读 user 库。构造时查库会让启动串行跑完所有页面。</remarks>
    public void EnsureLoaded()
    {
        if (_loaded || _query is null)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>库存行。</summary>
    public ObservableCollection<InventoryRowViewModel> Rows { get; } = [];

    /// <summary>状态栏。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>是否正在从 ESI 同步资产。</summary>
    /// <remarks>用于禁用按钮：同步要写库，重复点会互相打断。</remarks>
    [ObservableProperty]
    public partial bool IsSyncing { get; set; }

    /// <summary>从 ESI 同步全部已授权角色的资产，然后刷新列表。</summary>
    /// <remarks>
    /// 副作用：调 ESI、**写本地库**（仅 ESI 归属的机库）、刷新 <see cref="Rows"/>。
    /// 失败不抛给 UI：单角色失败不该让整轮同步白做，逐个记入状态栏。
    /// </remarks>
    [RelayCommand]
    public async Task SyncAssetsAsync()
    {
        if (_assetSync is null)
        {
            StatusText = "资产同步不可用：需要先授权角色并配置 ESI 客户端。";
            return;
        }

        if (IsSyncing)
        {
            return;
        }

        IsSyncing = true;
        try
        {
            // 注意：角色列表来自令牌仓储，不在这里猜。
            var synced = 0;
            var received = 0;
            var included = 0;
            var errors = new List<string>();

            foreach (var character in AuthorizedCharacters)
            {
                try
                {
                    var result = await _assetSync.SyncAsync(character).ConfigureAwait(true);
                    synced++;
                    received += result.Received;
                    included += result.Included;
                }
                catch (EsiAuthException ex)
                {
                    errors.Add($"{character}: {ex.Message}");
                }
                catch (EsiRequestException ex)
                {
                    errors.Add($"{character}: {ex.Message}");
                }
            }

            Reload();

            StatusText = errors.Count == 0
                ? $"已从 ESI 同步 {synced} 个角色：收到 {received} 条，计入库存 {included} 条"
                : $"同步完成 {synced} 个角色，{errors.Count} 个失败：{string.Join("；", errors)}";
        }
        finally
        {
            IsSyncing = false;
        }
    }

    /// <summary>已授权的角色 id 列表；由组合根注入。</summary>
    /// <remarks>空集合表示没有可用角色，同步命令会提示先授权。</remarks>
    public IReadOnlyList<int> AuthorizedCharacters { get; init; } = [];

    /// <summary>要录入的机库 id。</summary>
    [ObservableProperty]
    public partial string EditHangarId { get; set; } = string.Empty;

    /// <summary>要录入的物品类型 id。</summary>
    [ObservableProperty]
    public partial string EditTypeId { get; set; } = string.Empty;

    /// <summary>要录入的数量。</summary>
    [ObservableProperty]
    public partial string EditQuantity { get; set; } = string.Empty;

    /// <summary>要录入的单位成本。</summary>
    [ObservableProperty]
    public partial string EditCost { get; set; } = string.Empty;

    /// <summary>录入操作的状态。</summary>
    [ObservableProperty]
    public partial string EditStatus { get; set; } = "填机库 id、物品 id、数量后点「录入」。已有物品会按加权平均合并成本。";

    /// <summary>录入物品到机库。</summary>
    /// <remarks>
    /// 副作用：写 user.inventory_items，然后刷新列表。
    /// **这里是 v2 之前缺的写路径**：没有它，用户只能靠 ESI 同步，
    /// 手工仓库与未同步的角色全都录不进来。
    /// </remarks>
    [RelayCommand]
    public async Task AddItemAsync()
    {
        if (_command is null)
        {
            EditStatus = "不可用：数据库未就绪。";
            return;
        }

        if (!long.TryParse(EditHangarId, out var hangarId) || hangarId <= 0)
        {
            EditStatus = "机库 id 要是正整数。";
            return;
        }

        if (!int.TryParse(EditTypeId, out var typeId) || typeId <= 0)
        {
            EditStatus = "物品 id 要是正整数。";
            return;
        }

        if (!long.TryParse(EditQuantity, out var quantity) || quantity <= 0)
        {
            EditStatus = "数量要大于 0。";
            return;
        }

        var cost = double.TryParse(EditCost, out var parsed) ? parsed : 0;

        var result = _command.AddItem(hangarId, typeId, quantity, cost);

        EditStatus = result.Ok
            ? $"已录入：机库 {hangarId} 物品 {typeId} × {quantity}。"
            : "录入失败：" + result.Error;

        if (result.Ok)
        {
            EditQuantity = string.Empty;
            EditCost = string.Empty;
            await ReloadAsync().ConfigureAwait(true);
        }
    }

    /// <summary>刷新列表（异步包装）。</summary>
    /// <remarks>副作用：读 user 库。</remarks>
    private Task ReloadAsync()
    {
        Reload();
        return Task.CompletedTask;
    }

    /// <summary>重新载入。</summary>
/// <summary>Rebuild the hangar selector and keep the current choice when it still exists.</summary>
    /// <param name="all">Every inventory row.</param>
    private void RefreshHangars(IReadOnlyList<InventoryRow> all)
    {
        var previous = SelectedHangarId;
        Hangars.Clear();

        foreach (var group in all.GroupBy(row => row.HangarId).OrderBy(g => g.Key))
        {
            var name = group.First().HangarName ?? $"(机库 {group.Key})";
            Hangars.Add(new HangarChoice(group.Key, name));
        }

        if (Hangars.Count == 0)
        {
            SelectedHangarId = 0;
            return;
        }

        // Default to the largest hangar: that is where a paste import almost always belongs.
        SelectedHangarId = Hangars.Any(h => h.Id == previous)
            ? previous
            : Hangars.OrderByDescending(h => all.Count(r => r.HangarId == h.Id)).First().Id;
    }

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
            var all = _query.ListAll();

            // v1 scopes the page by hangar. Rebuild the selector from the rows, then keep
            // only the chosen hangar -- the same list feeds both, so a hangar can never be
            // selectable but empty, nor hold rows the selector does not know about.
            RefreshHangars(all);
            var rows = SelectedHangarId > 0
                ? all.Where(row => row.HangarId == SelectedHangarId).ToList()
                : all;

            // 规划占用是独立查询：它失败不该让整张库存表空掉，退化成全 0 并提示。
            IReadOnlyDictionary<int, long> usage;
            try
            {
                usage = _plannedUsage?.GetPlannedUsage() ?? EmptyUsage;
            }
            catch (Exception ex) when (IsDatabaseFailure(ex))
            {
                usage = EmptyUsage;
                StatusText = "规划占用读取失败，该三列按 0 显示：" + ex.Message;
            }

            // 市场估值同理：失败只让两列退化，不打空主表。
            IReadOnlyDictionary<int, MarketValuation> valuations = EmptyValuations;
            try
            {
                if (_valuation is not null)
                {
                    valuations = _valuation.GetValuations(
                        rows.Select(r => r.TypeId).Distinct(), DefaultHubRegion);
                }
            }
            catch (Exception ex) when (IsDatabaseFailure(ex))
            {
                valuations = EmptyValuations;
                StatusText = "市场估值读取失败，该两列按「—」显示：" + ex.Message;
            }

            Rows.Clear();
            foreach (var row in rows)
            {
                var planned = usage.TryGetValue(row.TypeId, out var value) ? value : 0;
                valuations.TryGetValue(row.TypeId, out var valuation);
                Rows.Add(new InventoryRowViewModel(row, planned, valuation));
            }

            if (!StatusText.StartsWith("规划占用", StringComparison.Ordinal)
                && !StatusText.StartsWith("市场估值", StringComparison.Ordinal))
            {
                var reliable = valuations.Values.Count(v => v.SellPriceReliable == true);
                var unreliable = valuations.Values.Count(v => v.SellPriceReliable == false);
                StatusText = string.Create(
                    CultureInfo.InvariantCulture,
                    $"共 {rows.Count} 行库存（10 列）· {usage.Count} 种有规划占用 · 估值可信 {reliable} / 不可信 {unreliable}");
            }
        }
        catch (InvalidOperationException ex)
        {
            Rows.Clear();
            StatusText = "载入失败：" + ex.Message;
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            Rows.Clear();
            StatusText = "数据库查询失败：" + ex.Message;
        }
    }

    private static readonly IReadOnlyDictionary<int, long> EmptyUsage = new Dictionary<int, long>();

    private static readonly IReadOnlyDictionary<int, MarketValuation> EmptyValuations =
        new Dictionary<int, MarketValuation>();

    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}

/// <summary>库存表的一行，按 v1 的 10 列提供显示文本。</summary>
public sealed class InventoryRowViewModel
{
    private readonly InventoryRow _source;
    private readonly long _plannedUsage;
    private readonly MarketValuation? _valuation;

    /// <summary>从查询行构造。</summary>
    /// <param name="source">查询行。</param>
    /// <param name="plannedUsage">该物品的规划占用；默认 0（未知）。</param>
    /// <param name="valuation">该物品的市场估值；缺省表示没有行情。</param>
    public InventoryRowViewModel(
        InventoryRow source,
        long plannedUsage = 0,
        MarketValuation? valuation = null)
    {
        ArgumentNullException.ThrowIfNull(source);
        _source = source;
        _plannedUsage = plannedUsage;
        _valuation = valuation;
    }

    /// <summary>v1 第 0 列：图标。</summary>
    public static string IconText => "—";

    /// <summary>v1 第 1 列：名称。</summary>
    public string Name => _source.ItemName ?? $"(未知物品 {_source.TypeId})";

    /// <summary>v1 第 2 列：库存数量。</summary>
    public string QuantityText => _source.Quantity.ToString("#,##0", CultureInfo.InvariantCulture);

    /// <summary>v1 第 3 列：单个成本记录。缺记录显示「—」而不是 0。</summary>
    public string CostPriceText => _source.CostPrice is null or 0
        ? "—"
        : _source.CostPrice.Value.ToString("#,##0.00", CultureInfo.InvariantCulture);

    /// <summary>v1 第 4 列：规划占用 —— 未完工计划还需要这个物品的数量。</summary>
    public string PlannedUsageText => _plannedUsage == 0
        ? "—"
        : _plannedUsage.ToString("#,##0", CultureInfo.InvariantCulture);

    /// <summary>v1 第 5 列：规划剩余 = 库存 − 规划占用（可为负，负表示不够）。</summary>
    public string PlannedRemainingText
    {
        get
        {
            if (_plannedUsage == 0)
            {
                return "—";
            }

            var remaining = _source.Quantity - _plannedUsage;
            return remaining.ToString("#,##0", CultureInfo.InvariantCulture);
        }
    }

    /// <summary>v1 第 6 列：缺口 = max(0, 规划占用 − 库存)。库存够时显示「-」。</summary>
    public string ShortfallText
    {
        get
        {
            var gap = InventoryDerived.Gap(_plannedUsage, _source.Quantity);
            return gap == 0 ? "-" : gap.ToString("#,##0", CultureInfo.InvariantCulture);
        }
    }

    /// <summary>v1 第 7 列：占用资金 = 单个成本记录 × 库存数量。</summary>
    public string LockedCapitalText
    {
        get
        {
            var isk = InventoryDerived.LockedIsk(_source.CostPrice, _source.Quantity);
            return isk <= 0 ? "—" : isk.ToString("#,##0", CultureInfo.InvariantCulture);
        }
    }

    /// <summary>v1 第 8 列：按卖单总价值 = 卖单价 × 库存数量。</summary>
    /// <remarks>卖价不可信时仍显示数字（用户可能就想看它值多少），但「估值可信」列会警示。</remarks>
    public string SellValueText
    {
        get
        {
            if (_valuation?.Snapshot.SellPrice is not { } sellPrice)
            {
                return "—";
            }

            var total = sellPrice * _source.Quantity;
            return total <= 0 ? "—" : total.ToString("#,##0", CultureInfo.InvariantCulture);
        }
    }

    // ── 排序用数值属性 ────────────────────────────────────────
    // 上面那些 *Text 是格式化后的字符串，DataGrid 直接绑会按字典序排
    // （"9,000" 排在 "10,000" 之后）。这几列语义上是数字，必须用数值属性排序。
    // 缺失值用 double.MinValue 让「—」沉底，不与真实的 0 混排。

    /// <summary>库存数量的排序值。</summary>
    public long QuantityValue => _source.Quantity;

    /// <summary>单个成本记录的排序值。</summary>
    public double CostPriceValue => _source.CostPrice ?? double.MinValue;

    /// <summary>规划占用的排序值。</summary>
    public long PlannedUsageValue => _plannedUsage;

    /// <summary>规划剩余的排序值。</summary>
    public long PlannedRemainingValue => _source.Quantity - _plannedUsage;

    /// <summary>缺口的排序值。</summary>
    public long ShortfallValue => InventoryDerived.Gap(_plannedUsage, _source.Quantity);

    /// <summary>占用资金的排序值。</summary>
    public double LockedCapitalValue => InventoryDerived.LockedIsk(_source.CostPrice, _source.Quantity);

    /// <summary>按卖单总价值的排序值。</summary>
    public double SellValueValue
        => _valuation?.Snapshot.SellPrice is { } sp ? sp * _source.Quantity : double.MinValue;

    /// <summary>v1 第 9 列：估值可信（三态）。</summary>
    /// <remarks>
    /// 判据来自 <see cref="MarketDepth.SellPriceReliable"/>，本处只做显示：
    /// null → 「-」（本来就没价，谈不上可信）、false → 警示、true → 「可」。
    /// </remarks>
    public string ValueReliableText
        => InventoryDerived.PriceCredibleText(_valuation?.SellPriceReliable);


    /// <summary>Whether this row has a material shortfall to buy.</summary>
    /// <remarks>Reuses the same value the column shows, so the colour cannot disagree.</remarks>
    public bool HasShortfall => ShortfallValue > 0;

    /// <summary>Whether the sell price backing the value columns is untrustworthy.</summary>
    /// <remarks>
    /// The three-state flag is computed in the domain; this only exposes it for the
    /// warning colour. Re-deriving the threshold here would drift from the domain rule.
    /// </remarks>
    public bool IsValueUnreliable => _valuation?.SellPriceReliable == false;
    /// <summary>估值不可信时给用户的完整说明（悬停提示用）。</summary>
    public string? ValueReliableTip
        => _valuation?.SellPriceReliable == false ? InventoryDerived.PriceUnreliableTip : null;

    /// <summary>Inventory row primary key, needed by delete.</summary>
    public long RowId => _source.Id;

    /// <summary>Item type id, needed by the quantity editor.</summary>
    public int TypeId => _source.TypeId;

    /// <summary>Stored quantity.</summary>
    public long Quantity => _source.Quantity;

    /// <summary>机库名（v1 十列里没有独立列，但列表需要能区分来源）。</summary>
    public string HangarName => _source.HangarName ?? $"(机库 {_source.HangarId})";
}

/// <summary>An entry of the hangar selector.</summary>
/// <param name="Id">Hangar id.</param>
/// <param name="Name">Display name.</param>
public sealed record HangarChoice(long Id, string Name)
{
    /// <inheritdoc />
    public override string ToString() => Name;
}
