using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Cart;

/// <summary>One cart line for display.</summary>
/// <param name="source">Source line.</param>
/// <param name="groupKey">Owning group key.</param>
public sealed partial class CartLineViewModel(CartLine source, string groupKey) : ViewModelBase
{
    /// <summary>Item type id.</summary>
    public int TypeId => source.TypeId;

    /// <summary>Group key.</summary>
    public string GroupKey => groupKey;

    /// <summary>Item name.</summary>
    public string Name => source.Name;

    /// <summary>Source hub.</summary>
    public string FromHub => source.FromHub;

    /// <summary>Destination hub.</summary>
    public string ToHub => source.ToHub;

    /// <summary>Quantity.</summary>
    [ObservableProperty]
    public partial int Quantity { get; set; } = source.Quantity;

    /// <summary>Whether the line is bought.</summary>
    public bool Purchased => source.Purchased;

    /// <summary>Purchased marker text.</summary>
    public string PurchasedText => source.Purchased ? "已购" : "";

    /// <summary>Unit spread.</summary>
    public string SpreadText => source.Spread.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Total profit = spread x quantity.</summary>
    public string ProfitText => (source.Spread * source.Quantity).ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Total volume = unit volume x quantity.</summary>
    public string VolumeText => (source.Volume * source.Quantity).ToString("N1", CultureInfo.InvariantCulture);
}

/// <summary>One direction group with its own header line.</summary>
/// <param name="source">Source group.</param>
public sealed class CartGroupViewModel(CartGroup source) : ViewModelBase
{
    /// <summary>Group key.</summary>
    public string Key => source.Key;

    /// <summary>Route label.</summary>
    public string Label => source.Label;

    /// <summary>Lines in this group.</summary>
    public ObservableCollection<CartLineViewModel> Lines { get; } =
        new(source.Lines.Select(line => new CartLineViewModel(line, source.Key)));

    /// <summary>Group subtotal profit.</summary>
    public string SubtotalText => source.Lines
        .Sum(l => l.Spread * l.Quantity)
        .ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Header text with the line count.</summary>
    public string HeaderText => $"{source.Label} · {source.Lines.Count} 项 · 小计 {SubtotalText} ISK";
}

/// <summary>Trade cart page (v1 TradeCartWindow).</summary>
/// <remarks>
/// <para>
/// A scratch pad filled while scanning the market and read while typing orders into
/// the game, so the list has to be glanceable and the quantity editable.
/// </para>
/// <para>
/// Grouped by direction: A->B, B->A and B->C are different trades and must not be
/// summed into one total.
/// </para>
/// </remarks>
public sealed partial class CartViewModel : ViewModelBase
{
    private readonly ITradeCartStore? _store;

    /// <summary>Create the page.</summary>
    /// <param name="store">Cart store; null means unavailable.</param>
    public CartViewModel(ITradeCartStore? store)
    {
        _store = store;
        StatusText = store is null ? "购物车不可用：请检查数据目录" : "就绪";
    }

    /// <summary>Direction groups.</summary>
    public ObservableCollection<CartGroupViewModel> Groups { get; } = [];

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    private bool _loaded;

    /// <summary>Load once on first display (idempotent).</summary>
    /// <remarks>Side effect: reads the cart file.</remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>Rebuild the list.</summary>
    /// <remarks>Side effect: reads the cart file.</remarks>
    [RelayCommand]
    public void Reload()
    {
        Groups.Clear();

        if (_store is null)
        {
            StatusText = "购物车不可用：请检查数据目录";
            return;
        }

        try
        {
            var groups = _store.Load();
            foreach (var group in groups)
            {
                Groups.Add(new CartGroupViewModel(group));
            }

            var lines = groups.Sum(g => g.Lines.Count);
            StatusText = lines == 0
                ? "购物车是空的 —— 在市场贸易页把看中的物品加进来。"
                : $"{groups.Count} 个方向 · {lines} 项";
        }
        catch (Exception ex) when (ex is System.IO.IOException or UnauthorizedAccessException)
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    /// <summary>Mark a line as bought or not.</summary>
    /// <param name="line">Line to toggle.</param>
    /// <returns>Nothing.</returns>
    /// <remarks>Side effect: rewrites the cart file.</remarks>
    [RelayCommand]
    public void TogglePurchased(CartLineViewModel? line)
    {
        if (_store is null || line is null)
        {
            return;
        }

        _store.TogglePurchased(line.TypeId, line.GroupKey);
        Reload();
    }

    /// <summary>Remove a line.</summary>
    /// <param name="line">Line to remove.</param>
    /// <returns>Nothing.</returns>
    /// <remarks>Side effect: rewrites the cart file.</remarks>
    [RelayCommand]
    public void RemoveLine(CartLineViewModel? line)
    {
        if (_store is null || line is null)
        {
            return;
        }

        _store.Remove(line.TypeId, line.GroupKey);
        Reload();
    }

    /// <summary>Drop every bought line.</summary>
    /// <returns>Nothing.</returns>
    /// <remarks>
    /// Kept separate from Remove: after shopping the user wants to clear the
    /// bought ones in one go, not click each line.
    /// </remarks>
    [RelayCommand]
    public void ClearPurchased()
    {
        if (_store is null)
        {
            return;
        }

        var removed = _store.ClearPurchased();
        StatusText = removed == 0 ? "没有标记为已购的项。" : $"已清理 {removed} 项。";
        Reload();
    }
}