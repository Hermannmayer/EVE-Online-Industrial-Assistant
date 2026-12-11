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

    /// <summary>Unit spread numeric value.</summary>
    public double UnitSpread => source.Spread;

    /// <summary>Unit volume numeric value.</summary>
    public double UnitVolume => source.Volume;

    /// <summary>Quantity.</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ProfitText))]
    [NotifyPropertyChangedFor(nameof(VolumeText))]
    public partial decimal Quantity { get; set; } = source.Quantity;

    /// <summary>Whether the line is bought.</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(PurchasedText))]
    public partial bool Purchased { get; set; } = source.Purchased;

    /// <summary>Purchased marker text.</summary>
    public string PurchasedText => Purchased ? "已购" : "";

    /// <summary>Unit spread.</summary>
    public string SpreadText => source.Spread.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Total profit = spread x quantity.</summary>
    public string ProfitText => (source.Spread * (double)Quantity).ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Total volume = unit volume x quantity.</summary>
    public string VolumeText => (source.Volume * (double)Quantity).ToString("N1", CultureInfo.InvariantCulture);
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
    public string SubtotalText => Lines
        .Sum(l => l.UnitSpread * (double)l.Quantity)
        .ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Group total volume.</summary>
    public string TotalVolumeText => Lines
        .Sum(l => l.UnitVolume * (double)l.Quantity)
        .ToString("N1", CultureInfo.InvariantCulture);

    /// <summary>Header text with the line count.</summary>
    public string HeaderText => $"{source.Label} · {Lines.Count} 项 · 小计 {SubtotalText} ISK";

    /// <summary>Notifies bindings that computed totals changed.</summary>
    public void RefreshTotals()
    {
        OnPropertyChanged(nameof(SubtotalText));
        OnPropertyChanged(nameof(TotalVolumeText));
        OnPropertyChanged(nameof(HeaderText));
    }
}

/// <summary>Trade cart page (v1 TradeCartWindow).</summary>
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

    /// <summary>Raised whenever cart lines or quantities change.</summary>
    public event Action? CartChanged;

    /// <summary>Direction groups.</summary>
    public ObservableCollection<CartGroupViewModel> Groups { get; } = [];

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Transient copy feedback text.</summary>
    [ObservableProperty]
    public partial string CopyHintText { get; set; } = string.Empty;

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
            CartChanged?.Invoke();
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

        CartChanged?.Invoke();
    }

    /// <summary>Persist a quantity edit on a cart line and refresh totals.</summary>
    public void UpdateQuantity(CartLineViewModel? line)
    {
        if (line is null)
        {
            return;
        }

        var clamped = Math.Max(1, (int)Math.Round(line.Quantity));
        if (line.Quantity != clamped)
        {
            line.Quantity = clamped;
        }

        _store?.SetQuantity(line.TypeId, line.GroupKey, clamped);
        var group = Groups.FirstOrDefault(g => string.Equals(g.Key, line.GroupKey, StringComparison.Ordinal));
        group?.RefreshTotals();
        CartChanged?.Invoke();
    }

    /// <summary>Mark a line as bought or not.</summary>
    [RelayCommand]
    public void TogglePurchased(CartLineViewModel? line)
    {
        if (line is null)
        {
            return;
        }

        if (_store is not null)
        {
            _store.TogglePurchased(line.TypeId, line.GroupKey);
            Reload();
            return;
        }

        line.Purchased = !line.Purchased;
        CartChanged?.Invoke();
    }

    /// <summary>Remove a line.</summary>
    [RelayCommand]
    public void RemoveLine(CartLineViewModel? line)
    {
        if (line is null)
        {
            return;
        }

        if (_store is not null)
        {
            _store.Remove(line.TypeId, line.GroupKey);
            Reload();
            return;
        }

        var group = Groups.FirstOrDefault(g => string.Equals(g.Key, line.GroupKey, StringComparison.Ordinal));
        if (group is not null)
        {
            group.Lines.Remove(line);
            if (group.Lines.Count == 0)
            {
                Groups.Remove(group);
            }
            else
            {
                group.RefreshTotals();
            }
        }

        CartChanged?.Invoke();
    }

    /// <summary>Drop every line already marked as bought.</summary>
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
