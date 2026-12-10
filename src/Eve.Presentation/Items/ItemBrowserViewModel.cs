using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Items;

/// <summary>物品查询页：按名称搜索物品，展示分组与体积。</summary>
/// <remarks>
/// 只读页面。所有数据来自 <see cref="IItemQuery"/>，本类不直接访问数据库；
/// 数据库不存在或查询失败时把原因写进 <see cref="StatusText"/>，不让界面崩溃。
/// </remarks>
public sealed partial class ItemBrowserViewModel : ViewModelBase
{
    private const int PageSize = 200;

    private readonly IItemQuery? _query;
    private readonly IHubPriceQuery? _hubPrices;
    private readonly Eve.Domain.Planning.IRecipeSource? _recipes;
    private readonly IMarketPriceQuery? _prices;
    private readonly IRefineQuery? _refine;
    private readonly IOpenOrderQuery? _openOrders;
    private readonly Eve.Application.Capacity.ICharCapacityQuery? _capacity;

    /// <summary>创建页面。</summary>
    /// <param name="query">物品查询；null 表示数据库不可用（页面显示提示而不是崩溃）。</param>
    public ItemBrowserViewModel(
        IItemQuery? query,
        IHubPriceQuery? hubPrices = null,
        Eve.Domain.Planning.IRecipeSource? recipes = null,
        IMarketPriceQuery? prices = null,
        IRefineQuery? refine = null,
        IOpenOrderQuery? openOrders = null,
        Eve.Application.Capacity.ICharCapacityQuery? capacity = null)
    {
        _query = query;
        _hubPrices = hubPrices;
        _recipes = recipes;
        _prices = prices;
        _refine = refine;
        _openOrders = openOrders;
        _capacity = capacity;
        StatusText = query is null
            ? "数据库不可用：请检查数据目录下的 reference.db"
            : "输入关键字开始搜索；留空显示前 " + PageSize.ToString(CultureInfo.InvariantCulture) + " 项";

        // **构造时不查库**：Navigation.Build 会一次性 new 出全部页面，
        // 每个页面都在构造时 Reload 的话，启动就要串行跑完所有页面的查询 ——
        // 用户看到的是「双击图标后窗口迟迟不出来」。改为首次显示时由 View 调 EnsureLoaded。
    }


    /// <summary>Line usage per character, shown in the left dashboard panel.</summary>
    /// <remarks>
    /// The dashboard answers "do I have a free line for this": a user looking at an item
    /// needs to know whether starting a job now is even possible. It is loaded with the
    /// page rather than per search because it does not depend on the keyword.
    /// </remarks>
    public ObservableCollection<CharCapacityRowViewModel> CharCapacities { get; } = [];

    /// <summary>Whether any character capacity is known.</summary>
    public bool HasCapacities => CharCapacities.Count > 0;


    /// <summary>Names matching what the user has typed so far, shown as a drop-down.</summary>
    /// <remarks>
    /// <para>
    /// Filled by the view's debounce timer rather than by the property setter: the debounce
    /// needs a timer, and a timer here would pull Avalonia into the presentation project.
    /// </para>
    /// <para>
    /// Suggestions are display names only. The list is a shortcut to a search, not a
    /// result set -- duplicating results here would let the two disagree.
    /// </para>
    /// </remarks>
    public ObservableCollection<string> Suggestions { get; } = [];

    /// <summary>Whether there is anything to show in the drop-down.</summary>
    public bool HasSuggestions => Suggestions.Count > 0;

    /// <summary>Raised whenever <see cref="Keyword"/> changes, from any source.</summary>
    /// <remarks>
    /// The view uses this to restart its debounce timer. Going through the property rather
    /// than a control event means the drop-down also reacts when the keyword is set
    /// programmatically -- by a suggestion click, a shortcut, or the automation tree.
    /// </remarks>
    public event EventHandler? KeywordChanged;

    partial void OnKeywordChanged(string value) => KeywordChanged?.Invoke(this, EventArgs.Empty);

    /// <summary>Rebuild the suggestion list from the current keyword.</summary>
    /// <remarks>纯查询；由视图的 200ms 防抖计时器调用，输入过程中不会每次按键都查库。</remarks>
    public void UpdateSuggestions()
    {
        Suggestions.Clear();

        var keyword = Keyword?.Trim() ?? string.Empty;
        if (_query is null || keyword.Length == 0)
        {
            OnPropertyChanged(nameof(HasSuggestions));
            return;
        }

        try
        {
            foreach (var item in _query.SearchByName(keyword, 15))
            {
                var name = item.ZhName ?? item.EnName;
                if (!string.IsNullOrWhiteSpace(name) && !Suggestions.Contains(name))
                {
                    Suggestions.Add(name);
                }
            }
        }
        catch (InvalidOperationException)
        {
            // 联想失败不该影响主搜索。
        }

        OnPropertyChanged(nameof(HasSuggestions));
    }

    /// <summary>Clear the keyword and reload the unfiltered list.</summary>
    [RelayCommand]
    public void ClearKeyword()
    {
        Keyword = string.Empty;
        Suggestions.Clear();
        OnPropertyChanged(nameof(HasSuggestions));
        Reload();
    }
    /// <summary>Reload the per-character line usage.</summary>
    /// <remarks>Plans change while the page is open (starting or delivering a job), so this is callable on demand.</remarks>
    [RelayCommand]
    public void ReloadCapacities()
    {
        CharCapacities.Clear();

        if (_capacity is null)
        {
            OnPropertyChanged(nameof(HasCapacities));
            return;
        }

        try
        {
            foreach (var row in _capacity.ListAll())
            {
                CharCapacities.Add(new CharCapacityRowViewModel(row));
            }
        }
        catch (InvalidOperationException)
        {
            // 容量读不到时面板留空即可，不影响物品查询本身。
        }

        OnPropertyChanged(nameof(HasCapacities));
    }

    /// <summary>Row the detail panel describes.</summary>
    [ObservableProperty]
    public partial ItemRowViewModel? SelectedItem { get; set; }

    /// <summary>This item's price at each trade hub.</summary>
    /// <remarks>
    /// The hub panel answers "where should I buy this", which a single price cannot:
    /// the hub you are standing in says nothing about whether hauling pays.
    /// </remarks>
    public ObservableCollection<HubPriceRowViewModel> HubPrices { get; } = [];

    /// <summary>Divider text under the hub panel; explains an empty table.</summary>
    [ObservableProperty]
    public partial string HubPriceHint { get; set; } = "选择一行查看该物品在各贸易中心的价格";

    /// <summary>How many of the product the material list is priced for.</summary>
    /// <remarks>
    /// Defaults to one so the panel first answers "what does one of these cost to make";
    /// a batch size only means something once that baseline is visible.
    /// </remarks>
    [ObservableProperty]
    public partial int RecipeRuns { get; set; } = 1;

    /// <summary>Index into <see cref="RecipeHubNames"/> for the material price centre.</summary>
    [ObservableProperty]
    public partial int RecipeHubIndex { get; set; }

    /// <summary>Hub names offered by the material panel's price centre selector.</summary>
    public IReadOnlyList<string> RecipeHubNames { get; } =
        Eve.Domain.Market.TradeHubs.All.Select(hub => hub.FullName).ToList();

    /// <summary>Flattened materials of the selected item's manufacturing chain.</summary>
    public ObservableCollection<RecipeMaterialRowViewModel> RecipeMaterials { get; } = [];

    /// <summary>Divider text under the material panel; explains an empty table.</summary>
    [ObservableProperty]
    public partial string RecipeHint { get; set; } = "选择一行查看制造所需材料";

    /// <summary>How many units are being refined.</summary>
    [ObservableProperty]
    public partial int RefineQuantity { get; set; } = 100;

    /// <summary>Yield used for the refine panel (0-1).</summary>
    /// <remarks>
    /// NPC station default. Player structures run higher (up to 90.6%), which the settings
    /// page will drive once the hangar facility settings exist; until then the conservative
    /// station rate is the honest default.
    /// </remarks>
    [ObservableProperty]
    public partial double RefineYield { get; set; } =
        Eve.Domain.Formulas.MarketFormulas.ReprocessingStationBase;

    /// <summary>Refined output lines.</summary>
    public ObservableCollection<RefineOutputRowViewModel> RefineOutput { get; } = [];

    /// <summary>Divider text under the refine panel.</summary>
    [ObservableProperty]
    public partial string RefineHint { get; set; } = "选择一行查看精炼产物";

    /// <summary>The character's own open orders.</summary>
    /// <remarks>
    /// Shown next to the lookup because "how much ISK is stuck in unfilled orders" is context
    /// for every trade decision, and it is the only panel here that is about the player rather
    /// than about the item.
    /// </remarks>
    public ObservableCollection<OpenOrderRowViewModel> OpenOrders { get; } = [];

    /// <summary>Summary line under the open-order list.</summary>
    [ObservableProperty]
    public partial string OpenOrdersHint { get; set; } = "读取中…";
    /// <summary>是否已做过首次加载。</summary>
    /// <remarks>纯状态标记，无副作用。</remarks>
    private bool _loaded;


    /// <summary>Reload the hub panel when the selection changes.</summary>
    /// <param name="value">Newly selected row.</param>
    /// <remarks>Side effect: reads mkt 库.</remarks>
    partial void OnSelectedItemChanged(ItemRowViewModel? value)
    {
        HubPrices.Clear();

        if (value is null)
        {
            HubPriceHint = "选择一行查看该物品在各贸易中心的价格";
            return;
        }

        if (_hubPrices is null)
        {
            HubPriceHint = "价格查询不可用：请检查数据目录下的 market.db";
            return;
        }

        try
        {
            var comparison = _hubPrices.Compare(value.TypeId);
            foreach (var hub in comparison.Hubs)
            {
                HubPrices.Add(new HubPriceRowViewModel(hub));
            }

            RefreshRecipe();
            RefreshRefine();
            HubPriceHint = HubPrices.Any(h => h.HasPrice)
                ? $"{value.Name} · 五个贸易中心比价（缺价显示「—」，不当作 0）"
                : $"{value.Name} · 五个贸易中心都没有报价";
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            HubPriceHint = "价格查询失败：数据库错误";
        }
    }

    /// <summary>Reload the material panel for the current selection and settings.</summary>
    /// <remarks>Side effect: reads bp / ref / mkt 库.</remarks>
    private void RefreshRecipe()
    {
        RecipeMaterials.Clear();

        if (SelectedItem is null)
        {
            RecipeHint = "选择一行查看制造所需材料";
            return;
        }

        if (_recipes is null || _query is null)
        {
            RecipeHint = "配方查询不可用：请检查数据目录";
            return;
        }

        try
        {
            var hub = RecipeHubIndex >= 0 && RecipeHubIndex < RecipeHubNames.Count
                ? Eve.Domain.Market.TradeHubs.All[RecipeHubIndex]
                : Eve.Domain.Market.TradeHubs.Jita;
            var regionId = hub.RegionId;
            var runs = Math.Max(1, RecipeRuns);

            // Expand the whole chain, not just the first level: a battleship's direct materials
            // include components that themselves need building, and v1 prices the flattened
            // list -- showing only the first layer makes the total far too low.
            //
            // ME is deliberately 0: v1 passes bp_me=0 here, because the panel answers
            // "what does the raw recipe need", not "what does my researched blueprint need".
            var root = Eve.Domain.Planning.BomTree.Expand(
                _recipes,
                SelectedItem.TypeId,
                runs,
                meLevel: 0,
                resolveName: typeId => _query.Find(typeId)?.ZhName ?? typeId.ToString(CultureInfo.InvariantCulture),
                resolveUnitPrice: typeId => _prices?.Find(typeId, regionId)?.SellPrice);

            var leaves = Eve.Domain.Planning.BomTree.Leaves(root).ToList();

            // An item with no blueprint comes back as a single leaf that is the item itself.
            // Rendering that reads as "三钛合金 needs 1 三钛合金", which looks like a recipe.
            // v1 guards against exactly this; reproduce the guard rather than show nonsense.
            if (leaves.Count == 0 || leaves.All(leaf => leaf.TypeId == SelectedItem.TypeId))
            {
                RecipeHint = $"{SelectedItem.Name} 没有制造配方（基础材料 / 无蓝图）";
                return;
            }

            var total = 0.0;
            var missing = 0;
            foreach (var leaf in leaves)
            {
                var row = new RecipeMaterialRowViewModel(leaf);
                RecipeMaterials.Add(row);
                if (row.SubtotalValue is null)
                {
                    missing++;
                }
                else
                {
                    total += row.SubtotalValue.Value;
                }
            }

            var summary = $"共 {leaves.Count} 种材料 · {hub.Name} · {runs} 个 · 合计（卖价）{total:N0} ISK";
            RecipeHint = missing > 0
                ? summary + $"（{missing} 种缺价未计入）"
                : summary;
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            RecipeHint = "配方查询失败：数据库错误";
        }
    }

    partial void OnRecipeRunsChanged(int value) => RefreshRecipe();

    partial void OnRecipeHubIndexChanged(int value) => RefreshRecipe();

    /// <summary>Reload the refine panel for the current selection.</summary>
    /// <remarks>Side effect: reads ref / mkt 库.</remarks>
    private void RefreshRefine()
    {
        RefineOutput.Clear();

        if (SelectedItem is null)
        {
            RefineHint = "选择一行查看精炼产物";
            return;
        }

        if (_refine is null)
        {
            RefineHint = "精炼查询不可用：请检查数据目录下的 reference.db";
            return;
        }

        try
        {
            var hub = RecipeHubIndex >= 0 && RecipeHubIndex < RecipeHubNames.Count
                ? Eve.Domain.Market.TradeHubs.All[RecipeHubIndex]
                : Eve.Domain.Market.TradeHubs.Jita;

            var source = _refine.Load(SelectedItem.TypeId, hub.RegionId);
            if (source.Materials.Count == 0)
            {
                RefineHint = $"{SelectedItem.Name} 不可精炼";
                return;
            }

            var outcome = Eve.Domain.Formulas.RefineMath.Compute(
                source.UnitPrice,
                Math.Max(1, RefineQuantity),
                RefineYield,
                source.Materials);

            foreach (var line in outcome.Output)
            {
                RefineOutput.Add(new RefineOutputRowViewModel(line));
            }

            RefineHint = string.Create(
                CultureInfo.InvariantCulture,
                $"产率 {outcome.YieldRate:P2} · 产出 {outcome.TotalValue:N0} / 输入 {outcome.InputValue:N0} ISK · 利润 {outcome.Profit:N0}（{outcome.MarginPercent:N1}%）");
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            RefineHint = "精炼查询失败：数据库错误";
        }
    }

    partial void OnRefineQuantityChanged(int value) => RefreshRefine();

    partial void OnRefineYieldChanged(double value) => RefreshRefine();

    /// <summary>Load the character's own open orders.</summary>
    /// <remarks>Side effect: reads user 库.</remarks>
    public void RefreshOpenOrders()
    {
        OpenOrders.Clear();

        if (_openOrders is null)
        {
            OpenOrdersHint = "挂单读取不可用：请检查数据目录下的 user.db";
            return;
        }

        try
        {
            var rows = _openOrders.ListAll();
            foreach (var row in rows)
            {
                OpenOrders.Add(new OpenOrderRowViewModel(row));
            }

            if (rows.Count == 0)
            {
                OpenOrdersHint = "没有挂单 —— 可在「设置」里从 ESI 同步，或粘贴游戏内订单导入";
                return;
            }

            var total = rows.Sum(row => row.RemainingValue);
            var sells = rows.Count(row => !row.IsBuy);
            OpenOrdersHint = string.Create(
                CultureInfo.InvariantCulture,
                $"共 {rows.Count} 笔（卖 {sells} / 买 {rows.Count - sells}）· 剩余价值 {total:N0} ISK");
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            OpenOrdersHint = "挂单读取失败：数据库错误";
        }
    }
    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>副作用：读 ref 库。多次调用只生效一次。</remarks>
    public void EnsureLoaded()
    {
        if (_loaded || _query is null)
        {
            return;
        }

        _loaded = true;
        Reload();
        RefreshOpenOrders();
    }

    /// <summary>当前结果集。</summary>
    public ObservableCollection<ItemRowViewModel> Results { get; } = [];

    /// <summary>搜索框内容。</summary>
    [ObservableProperty]
    public partial string Keyword { get; set; } = string.Empty;

    /// <summary>状态栏文本。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>判断异常是否来自数据访问层。</summary>
    /// <param name="exception">捕获到的异常。</param>
    /// <returns>来自数据库驱动时返回 true。</returns>
    /// <remarks>
    /// 按命名空间判断而不是直接 catch <c>SqliteException</c>：Presentation 不引用 Sqlite 包（分层铁律）。
    /// 这不是「裸 catch」—— 异常类型是明确限定的，且只在这一处、只为把原因显示给用户。
    /// 纯函数，无副作用。
    /// </remarks>
    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;

    /// <summary>执行搜索并刷新列表。</summary>
    /// <remarks>副作用：清空并重建 <see cref="Results"/>，改写 <see cref="StatusText"/>。</remarks>
    [RelayCommand]
    public void Reload()
    {
        if (_query is null)
        {
            return;
        }

        try
        {
            var rows = _query.SearchByName(Keyword, PageSize);

            Results.Clear();
            foreach (var item in rows)
            {
                Results.Add(new ItemRowViewModel(item));
            }

            StatusText = rows.Count == 0
                ? $"没有匹配「{Keyword}」的物品"
                : string.Create(CultureInfo.InvariantCulture, $"共 {rows.Count} 条（上限 {PageSize}）");
        }
        catch (InvalidOperationException ex)
        {
            // Presentation 层不引用 Microsoft.Data.Sqlite（分层铁律），所以这里捕不到
            // SqliteException 这种具体类型；异常由 Infrastructure 的实现决定，
            // 页面只要能显示原因即可，不需要知道驱动是谁。
            Results.Clear();
            StatusText = "查询失败：" + ex.Message;
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            Results.Clear();
            StatusText = "数据库查询失败：" + ex.Message;
        }
    }
}

/// <summary>物品查询结果的一行。</summary>
public sealed class ItemRowViewModel
{
    /// <summary>从查询结果构造一行。</summary>
    /// <param name="item">物品摘要。</param>
    public ItemRowViewModel(ItemSummary item)
    {
        ArgumentNullException.ThrowIfNull(item);

        TypeId = item.TypeId;
        Name = item.ZhName ?? item.EnName ?? "(无名)";
        EnglishName = item.EnName ?? string.Empty;
        GroupName = item.ZhGroupName ?? string.Empty;
        VolumeText = item.Volume is null
            ? "—"
            : item.Volume.Value.ToString("#,##0.###", CultureInfo.InvariantCulture) + " m³";
    }

    /// <summary>类型 ID。</summary>
    public int TypeId { get; }

    /// <summary>中文名（缺失时回退英文名）。</summary>
    public string Name { get; }

    /// <summary>英文名。</summary>
    public string EnglishName { get; }

    /// <summary>分组名。
    /// </summary>
    /// <remarks>取自 item.zh_group_name：本机 category 表 47 行名称全为空串，不能用它。</remarks>
    public string GroupName { get; }

    /// <summary>体积展示文本；缺失显示为破折号而不是 0。</summary>
    public string VolumeText { get; }

}

/// <summary>One row of the cross-hub price panel.</summary>
/// <remarks>
/// Missing prices render as an em dash rather than 0: in this program a missing price is
/// not the same fact as a price of zero, and showing 0 would read as "free" rather than
/// "no data".
/// </remarks>
public sealed class HubPriceRowViewModel
{
    private readonly HubPriceRow _source;

    /// <summary>Create a row.</summary>
    /// <param name="source">Underlying price row.</param>
    public HubPriceRowViewModel(HubPriceRow source)
    {
        ArgumentNullException.ThrowIfNull(source);
        _source = source;
    }

    /// <summary>Hub name.</summary>
    public string HubName => _source.HubName;

    /// <summary>Whether this hub has any price at all.</summary>
    public bool HasPrice => _source.BuyPrice is not null || _source.SellPrice is not null;

    /// <summary>Highest buy order, or an em dash.</summary>
    public string BuyText => Format(_source.BuyPrice);

    /// <summary>Lowest sell order, or an em dash.</summary>
    public string SellText => Format(_source.SellPrice);

    /// <summary>Value the buy column sorts on.</summary>
    public double BuyValue => _source.BuyPrice ?? double.NegativeInfinity;

    /// <summary>Value the sell column sorts on.</summary>
    public double SellValue => _source.SellPrice ?? double.NegativeInfinity;

    /// <summary>Whether the sell price has enough depth to trust.</summary>
    public string ReliableText => _source.SellPriceReliable switch
    {
        true => "可信",
        false => "不可信",
        _ => "—",
    };

    /// <summary>Whether the sell side is thin.</summary>
    public bool IsUnreliable => _source.SellPriceReliable == false;

    private static string Format(double? value)
        => value is null ? "—" : value.Value.ToString("N2", CultureInfo.InvariantCulture);
}

/// <summary>One flattened material of a manufacturing chain.</summary>
/// <remarks>
/// Subtotal is null rather than 0 when the leaf has no price: a zero subtotal would read as
/// "this material is free" and quietly understate the total.
/// </remarks>
public sealed class RecipeMaterialRowViewModel
{
    private readonly Eve.Domain.Planning.BomNode _source;

    /// <summary>Create a row.</summary>
    /// <param name="source">Leaf node from the expanded chain.</param>
    public RecipeMaterialRowViewModel(Eve.Domain.Planning.BomNode source)
    {
        ArgumentNullException.ThrowIfNull(source);
        _source = source;
    }

    /// <summary>Material name.</summary>
    public string Name => _source.Name;

    /// <summary>How many units the chain needs.</summary>
    public string QuantityText => _source.Quantity.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Sort key for the quantity column.</summary>
    public double QuantityValue => _source.Quantity;

    /// <summary>Unit price at the chosen hub, or an em dash.</summary>
    public string UnitPriceText
        => _source.UnitPrice > 0
            ? _source.UnitPrice.ToString("N2", CultureInfo.InvariantCulture)
            : "—";

    /// <summary>Value the unit-price column sorts on.</summary>
    /// <remarks>
    /// Separate from <see cref="UnitPriceText"/> because sorting the formatted text would order
    /// "1,000.00" before "9.00" -- string order, not numeric order.
    /// </remarks>
    public double UnitPriceValue => _source.UnitPrice;

    /// <summary>Subtotal, or an em dash when there is no price.</summary>
    public string SubtotalText
        => SubtotalValue is null
            ? "—"
            : SubtotalValue.Value.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Subtotal value; null when unpriced.</summary>
    public double? SubtotalValue => _source.UnitPrice > 0 ? _source.UnitPrice * _source.Quantity : null;
}

/// <summary>One produced line of a refining breakdown.</summary>
public sealed class RefineOutputRowViewModel
{
    private readonly Eve.Domain.Formulas.RefineOutputLine _source;

    /// <summary>Create a row.</summary>
    /// <param name="source">Computed output line.</param>
    public RefineOutputRowViewModel(Eve.Domain.Formulas.RefineOutputLine source)
    {
        ArgumentNullException.ThrowIfNull(source);
        _source = source;
    }

    /// <summary>Material name.</summary>
    public string Name => _source.Name;

    /// <summary>Units produced.</summary>
    public string QuantityText => _source.Quantity.ToString("N2", CultureInfo.InvariantCulture);

    /// <summary>Sort key for quantity.</summary>
    public double QuantityValue => _source.Quantity;

    /// <summary>Unit price, or an em dash when there is no listing.</summary>
    public string UnitPriceText => _source.UnitPrice > 0
        ? _source.UnitPrice.ToString("N2", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>Unit price sort key.</summary>
    public double UnitPriceValue => _source.UnitPrice;

    /// <summary>Line total.</summary>
    public string TotalText => _source.Total.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Sort key for the total.</summary>
    public double TotalValue => _source.Total;
}

/// <summary>One of the character's open market orders, formatted for display.</summary>
public sealed class OpenOrderRowViewModel
{
    private readonly Eve.Application.Queries.OpenOrderRow _source;

    /// <summary>Create a row.</summary>
    /// <param name="source">Underlying order.</param>
    public OpenOrderRowViewModel(Eve.Application.Queries.OpenOrderRow source)
    {
        ArgumentNullException.ThrowIfNull(source);
        _source = source;
    }

    /// <summary>Buy or sell.</summary>
    public string SideText => _source.IsBuy ? "买单" : "卖单";

    /// <summary>Item name.</summary>
    public string TypeName => _source.TypeName ?? $"#{_source.TypeId}";

    /// <summary>Unit price.</summary>
    public string PriceText => _source.Price.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Price sort key.</summary>
    public double PriceValue => _source.Price;

    /// <summary>Remaining over total.</summary>
    public string VolumeText => string.Create(
        CultureInfo.InvariantCulture,
        $"{_source.VolumeRemain:N0} / {_source.VolumeTotal:N0}");

    /// <summary>Remaining units, for sorting the "remaining / total" column.</summary>
    /// <remarks>
    /// The column shows both numbers, so its own text cannot be ordered numerically;
    /// sorting by what is left is the useful order (what still needs selling).
    /// </remarks>
    public long VolumeRemainValue => _source.VolumeRemain;

    /// <summary>Fill percentage; how much is left to sell.</summary>
    public double RemainingPercent => _source.RemainingPercent;

    /// <summary>Fill percentage text.</summary>
    public string RemainingText => string.Create(
        CultureInfo.InvariantCulture,
        $"{_source.RemainingPercent:N1}%");

    /// <summary>Value still tied up.</summary>
    public string RemainingValueText => _source.RemainingValue.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Value sort key.</summary>
    public double RemainingValue => _source.RemainingValue;

    /// <summary>Where the order sits.</summary>
    public string LocationName => _source.LocationName ?? "—";

    /// <summary>Whether it is a corporation order.</summary>
    public string Owner => _source.IsCorp ? "军团" : "个人";
}
