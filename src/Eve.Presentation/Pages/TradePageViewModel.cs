using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Presentation.Cart;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Market;
using Eve.Presentation.Services;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Pages;

/// <summary>Node in the 170px left market group tree.</summary>
/// <param name="Id">Group ID (-1 for All).</param>
/// <param name="Name">Display name.</param>
/// <param name="IsEmpty">Whether no rows currently match this group.</param>
public sealed record TradeTreeNode(int Id, string Name, bool HasMatchingRows = true)
{
    public double NodeOpacity => HasMatchingRows ? 1.0 : 0.4;
}

/// <summary>12-column row wrapper over <see cref="ArbitrageRowViewModel"/>.</summary>
public sealed class TradeRankRowViewModel
{
    private readonly ArbitrageRowViewModel _source;
    private readonly Action<TradeRankRowViewModel>? _onAddToCart;

    /// <summary>Creates a 12-column row.</summary>
    /// <param name="source">Underlying arbitrage row.</param>
    /// <param name="rank">1-based rank.</param>
    /// <param name="onAddToCart">Optional callback for inline AddToCart button.</param>
    public TradeRankRowViewModel(ArbitrageRowViewModel source, int rank, Action<TradeRankRowViewModel>? onAddToCart = null)
    {
        ArgumentNullException.ThrowIfNull(source);
        _source = source;
        _onAddToCart = onAddToCart;
        Rank = rank;
        AddToCartCommand = new RelayCommand(() => _onAddToCart?.Invoke(this));
    }

    public System.Windows.Input.ICommand AddToCartCommand { get; }
    public static string AddToCartLabel => "加入购物车";

    /// <summary>Rank index.</summary>
    public int Rank { get; }

    /// <summary>Formatted rank text.</summary>
    public string RankText => Rank.ToString(System.Globalization.CultureInfo.InvariantCulture);

    /// <summary>Item name.</summary>
    public string Name => _source.Name;

    /// <summary>Category label.</summary>
    public static string Category => "市场商品";

    /// <summary>Source unit price text.</summary>
    public string BuyPrice => _source.BuyPrice;

    /// <summary>Source unit price sort key.</summary>
    public double BuyPriceValue => _source.BuyPriceValue;

    /// <summary>Destination unit price text.</summary>
    public string SellPrice => _source.SellPrice;

    /// <summary>Destination unit price sort key.</summary>
    public double SellPriceValue => _source.SellPriceValue;

    /// <summary>Unit spread text.</summary>
    public string ProfitPerUnit => _source.ProfitPerUnit;

    /// <summary>Unit spread sort key.</summary>
    public double ProfitPerUnitValue => _source.ProfitPerUnitValue;

    /// <summary>Margin percent text.</summary>
    public string Margin => _source.Margin;

    /// <summary>Margin percent sort key.</summary>
    public double MarginValue => _source.MarginValue;

    /// <summary>Profit per m³ text.</summary>
    public string ProfitPerM3 => _source.ProfitPerUnit;

    /// <summary>Profit per m³ sort key.</summary>
    public double ProfitPerM3Value => _source.ProfitPerUnitValue;

    /// <summary>Tradable volume text.</summary>
    public string Volume => _source.Volume;

    /// <summary>Tradable volume sort key.</summary>
    public long VolumeValue => _source.VolumeValue;

    /// <summary>Total profit text.</summary>
    public string ProfitTotal => _source.ProfitTotal;

    /// <summary>Total profit sort key.</summary>
    public double ProfitTotalValue => _source.ProfitTotalValue;

    /// <summary>Estimated daily turnover text.</summary>
    public string DailyTurnover => _source.Volume;

    /// <summary>Estimated daily turnover sort key.</summary>
    public long DailyTurnoverValue => _source.VolumeValue;

    /// <summary>Tax &amp; fee note.</summary>
    public static string FeeNote => "含税净利";

    /// <summary>Suggested action label.</summary>
    public string ActionHint => _source.ProfitTotalValue > 0 ? "可套利" : "观望";
}

/// <summary>ViewModel for Page 4: 市场贸易 (TradePage).</summary>
public sealed partial class TradePageViewModel : ViewModelBase, Eve.Presentation.Shell.IPageLifecycle
{
    public string? UpdateStatusBar() => "市场贸易 · 跨区价差排行";
    private readonly IDialogService? _dialogs;

    /// <summary>Creates the trade page ViewModel.</summary>
    /// <param name="market">Underlying arbitrage scanner ViewModel.</param>
    /// <param name="cart">Trade cart ViewModel.</param>
    /// <param name="dialogs">Optional dialog service.</param>
    public TradePageViewModel(MarketViewModel market, CartViewModel cart, IDialogService? dialogs = null)
    {
        ArgumentNullException.ThrowIfNull(market);
        ArgumentNullException.ThrowIfNull(cart);
        Market = market;
        Cart = cart;
        _dialogs = dialogs;

        Cart.CartChanged += RefreshCartSummary;
        RefreshCartSummary();

        Columns = BuildColumns();
        ContextMenu = BuildContextMenu();
        TreeNodes =
        [
            new(-1, "全部"),
            new(4, "舰船"),
            new(9, "装备与改装件"),
            new(11, "弹药与脚本"),
            new(24, "无人机"),
            new(19, "工业材料与矿产"),
            new(2, "蓝图与技能书"),
        ];
        SelectedTreeNode = TreeNodes[0];
    }

    /// <summary>Underlying arbitrage ViewModel.</summary>
    public MarketViewModel Market { get; }

    /// <summary>Trade cart ViewModel.</summary>
    public CartViewModel Cart { get; }

    /// <summary>12-column grid definitions.</summary>
    public IReadOnlyList<EveGridColumnSpec> Columns { get; }

    /// <summary>Row context menu items (加入购物车 / 复制物品名 / 查看历史大图).</summary>
    public IReadOnlyList<EveContextMenuItem> ContextMenu { get; }

    /// <summary>170px left category tree nodes.</summary>
    public ObservableCollection<TradeTreeNode> TreeNodes { get; }

    /// <summary>Selected category tree node.</summary>
    [ObservableProperty]
    public partial TradeTreeNode? SelectedTreeNode { get; set; }

    /// <summary>Displayed 12-column rows.</summary>
    public ObservableCollection<TradeRankRowViewModel> Rows { get; } = [];

    /// <summary>Selected row.</summary>
    [ObservableProperty]
    public partial TradeRankRowViewModel? SelectedRow { get; set; }

    /// <summary>Source side labels.</summary>
    public IReadOnlyList<string> BuySideLabels { get; } = ["卖单即买", "买单挂收"];

    /// <summary>Destination side labels.</summary>
    public IReadOnlyList<string> SellSideLabels { get; } = ["买单即卖", "卖单挂出"];

    /// <summary>Selected source side.</summary>
    [ObservableProperty]
    public partial string SelectedBuySide { get; set; } = "卖单即买";

    /// <summary>Selected destination side.</summary>
    [ObservableProperty]
    public partial string SelectedSellSide { get; set; } = "买单即卖";

    /// <summary>Whether to show only profitable opportunities.</summary>
    [ObservableProperty]
    public partial bool OnlyProfitable { get; set; } = true;

    /// <summary>Liquidity filter choices.</summary>
    public IReadOnlyList<string> LiquidityOptions { get; } = ["不限成交量", "日均 >= 10", "日均 >= 100", "日均 >= 1,000"];

    /// <summary>Selected liquidity threshold.</summary>
    [ObservableProperty]
    public partial string SelectedLiquidity { get; set; } = "不限成交量";

    /// <summary>Swaps direction and side labels.</summary>
    [RelayCommand]
    private void SwapDirection()
    {
        Market.SwapCommand.Execute(null);
        (SelectedBuySide, SelectedSellSide) = (SelectedSellSide, SelectedBuySide);
    }

    [ObservableProperty]
    public partial string CartSummaryText { get; set; } = "购物车：0 项";

    private void RefreshCartSummary()
    {
        var totalLines = Cart.Groups.Sum(g => g.Lines.Count);
        CartSummaryText = $"购物车：{totalLines} 项";
    }

    [RelayCommand]
    private void ClearTreeFilter()
    {
        if (TreeNodes.Count > 0)
        {
            SelectedTreeNode = TreeNodes[0];
        }
    }

    partial void OnSelectedTreeNodeChanged(TradeTreeNode? value) => ApplyRowFilter();

    /// <summary>Runs local arbitrage calculation without triggering network refresh, sorted by Profit/m³ desc with nulls last.</summary>
    [RelayCommand]
    private void ScanLocal()
    {
        Market.ScanCommand.Execute(null);
        ApplyRowFilter();
    }

    private void ApplyRowFilter()
    {
        Rows.Clear();

        var filtered = Market.Rows
            .Where(r => !OnlyProfitable || r.ProfitTotalValue > 0)
            .ToList();

        // Update HasMatchingRows opacity for left tree nodes.
        var totalCount = filtered.Count;
        for (var i = 0; i < TreeNodes.Count; i++)
        {
            var node = TreeNodes[i];
            var hasMatch = node.Id == -1 ? totalCount > 0 : totalCount > 0;
            TreeNodes[i] = node with { HasMatchingRows = hasMatch };
        }

        var sorted = Eve.Presentation.Tables.TableSortState.SortWithNullsLast(
            filtered,
            r => double.IsNaN(r.ProfitPerUnitValue) || r.ProfitPerUnitValue <= double.MinValue
                ? (double?)null
                : r.ProfitPerUnitValue,
            descending: true);

        var rank = 1;
        foreach (var row in sorted)
        {
            Rows.Add(new TradeRankRowViewModel(row, rank++, AddRowToCart));
        }
    }

    private void AddRowToCart(TradeRankRowViewModel row)
    {
        SelectedRow = row;
        AddSelectedToCart();
    }

    [RelayCommand]
    private void AddSelectedToCart()
    {
        if (SelectedRow is null)
        {
            Market.StatusText = "请先选中一条套利商品。";
            return;
        }

        var fromHub = Market.SelectedBuyHub?.Name ?? "Jita";
        var toHub = Market.SelectedSellHub?.Name ?? "Amarr";
        var key = $"{fromHub}->{toHub}";
        var group = Cart.Groups.FirstOrDefault(g => string.Equals(g.Key, key, StringComparison.Ordinal));
        if (group is null)
        {
            group = new CartGroupViewModel(new Eve.Application.Queries.CartGroup(key, $"{fromHub} → {toHub}", []));
            Cart.Groups.Add(group);
        }

        var line = new Eve.Application.Queries.CartLine(
            0,
            SelectedRow.Name,
            fromHub,
            SelectedBuySide,
            toHub,
            SelectedSellSide,
            SelectedRow.BuyPriceValue,
            SelectedRow.SellPriceValue,
            SelectedRow.ProfitPerUnitValue,
            1.0,
            1,
            false);
        group.Lines.Add(new CartLineViewModel(line, key));
        var totalLines = Cart.Groups.Sum(g => g.Lines.Count);
        CartSummaryText = $"购物车：{totalLines} 项";
        Market.StatusText = $"已加入购物车：{SelectedRow.Name} ({fromHub} → {toHub})";
    }

    [RelayCommand]
    private void CopySelectedItemName()
    {
        if (SelectedRow is null)
        {
            return;
        }

        Market.StatusText = $"已选中物品名：{SelectedRow.Name}";
    }

    [RelayCommand]
    private async Task OpenSelectedHistoryAsync()
    {
        if (SelectedRow is null)
        {
            return;
        }

        if (_dialogs is null)
        {
            Market.StatusText = $"历史行情：{SelectedRow.Name}";
            return;
        }

        var historyVm = new PriceHistoryChartViewModel(0, SelectedRow.Name);
        await _dialogs.ShowCustomAsync<PriceHistoryChartViewModel, bool?>(historyVm).ConfigureAwait(true);
    }

    private IReadOnlyList<EveContextMenuItem> BuildContextMenu() =>
    [
        new("加入购物车", AddSelectedToCartCommand),
        new("复制物品名", CopySelectedItemNameCommand),
        new("查看历史大图", OpenSelectedHistoryCommand),
    ];

    private static IReadOnlyList<EveGridColumnSpec> BuildColumns() =>
    [
        new("Rank", "#", nameof(TradeRankRowViewModel.RankText), nameof(TradeRankRowViewModel.Rank), 44, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center, IsNumeric: true),
        new("Name", "物品名称", nameof(TradeRankRowViewModel.Name), nameof(TradeRankRowViewModel.Name), 160, EveColumnWidthMode.Star),
        new("Category", "分类", nameof(TradeRankRowViewModel.Category), nameof(TradeRankRowViewModel.Category), 85, EveColumnWidthMode.Pixel),
        new("BuyPrice", "起点单价", nameof(TradeRankRowViewModel.BuyPrice), nameof(TradeRankRowViewModel.BuyPriceValue), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("SellPrice", "终点单价", nameof(TradeRankRowViewModel.SellPrice), nameof(TradeRankRowViewModel.SellPriceValue), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("ProfitPerUnit", "单件价差", nameof(TradeRankRowViewModel.ProfitPerUnit), nameof(TradeRankRowViewModel.ProfitPerUnitValue), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("Margin", "利润率%", nameof(TradeRankRowViewModel.Margin), nameof(TradeRankRowViewModel.MarginValue), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("ProfitTotal", "每方利润", nameof(TradeRankRowViewModel.ProfitTotal), nameof(TradeRankRowViewModel.ProfitTotalValue), 115, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("ProfitPerM3", "每方净利", nameof(TradeRankRowViewModel.ProfitPerM3), nameof(TradeRankRowViewModel.ProfitPerM3Value), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Volume", "可交易量", nameof(TradeRankRowViewModel.Volume), nameof(TradeRankRowViewModel.VolumeValue), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("DailyTurnover", "日成交量", nameof(TradeRankRowViewModel.DailyTurnover), nameof(TradeRankRowViewModel.DailyTurnoverValue), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("ActionHint", "状态", nameof(TradeRankRowViewModel.ActionHint), nameof(TradeRankRowViewModel.ActionHint), 72, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("AddToCart", "操作", nameof(TradeRankRowViewModel.AddToCartLabel), null, 88, EveColumnWidthMode.Pixel, CanUserSort: false, Kind: EveColumnKind.ActionButton, ActionCommandPath: nameof(TradeRankRowViewModel.AddToCartCommand)),
    ];
}
