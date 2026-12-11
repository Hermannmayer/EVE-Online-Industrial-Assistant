using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application;
using Eve.Application.Commands;
using Eve.Application.Queries;

namespace Eve.Presentation.Procurement;

/// <summary>One procurement list row.</summary>
/// <param name="source">Source row.</param>
public sealed partial class ProcurementRowViewModel(ProcurementListRow source) : ViewModelBase
{
    private readonly double _unitVolume = source.ToBuy > 0 ? source.Volume / source.ToBuy : 0;

    /// <summary>Material type id.</summary>
    public int TypeId => source.TypeId;

    /// <summary>Material name.</summary>
    public string Name => source.Name;

    /// <summary>Total need.</summary>
    public double Need => source.Need;

    /// <summary>Stock on hand.</summary>
    public double Owned => source.Owned;

    /// <summary>Unit price numeric value.</summary>
    public double Price => source.Price;

    /// <summary>Quantity to buy (editable inline).</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(TotalText))]
    [NotifyPropertyChangedFor(nameof(VolumeText))]
    [NotifyPropertyChangedFor(nameof(NeedsBuying))]
    public partial decimal ToBuy { get; set; } = (decimal)source.ToBuy;

    /// <summary>Line subtotal numeric value.</summary>
    public double TotalAmount => ToBuy > 0 ? Price * (double)ToBuy : 0;

    /// <summary>Line volume numeric value.</summary>
    public double TotalVolume => ToBuy > 0 ? _unitVolume * (double)ToBuy : 0;

    /// <summary>Unit price.</summary>
    public string PriceText => ToBuy > 0
        ? Price.ToString("N2", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>Line subtotal.</summary>
    public string TotalText => ToBuy > 0
        ? TotalAmount.ToString("N0", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>Line volume.</summary>
    public string VolumeText => ToBuy > 0
        ? TotalVolume.ToString("N1", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>Whether anything still needs buying.</summary>
    public bool NeedsBuying => ToBuy > 0;
}

/// <summary>Procurement helper page (v1 ProcurementWindow).</summary>
public sealed partial class ProcurementViewModel : ViewModelBase, IDisposable
{
    private static readonly Dictionary<string, int> HubRegionMap = new(StringComparer.Ordinal)
    {
        ["吉他"] = 10000002,
        ["艾玛"] = 10000043,
        ["多迪谢"] = 10000032,
        ["伦斯"] = 10000030,
        ["赫克"] = 10000042,
    };

    private readonly IProcurementQuery? _query;
    private readonly IInventoryCommand? _inventoryCommand;
    private readonly IPlanExecutionCommand? _planExecution;
    private readonly IPlanQuery? _planQuery;
    private readonly IChangeFeed? _changeFeed;
    private CancellationTokenSource? _hintCts;

    /// <summary>Create the page.</summary>
    public ProcurementViewModel(
        IProcurementQuery? query,
        IInventoryCommand? inventoryCommand = null,
        IPlanExecutionCommand? planExecution = null,
        IPlanQuery? planQuery = null,
        IChangeFeed? changeFeed = null)
    {
        _query = query;
        _inventoryCommand = inventoryCommand;
        _planExecution = planExecution;
        _planQuery = planQuery;
        _changeFeed = changeFeed;
        StatusText = query is null ? "数据库不可用：请检查数据目录" : "就绪";
    }

    /// <summary>Materials still to buy.</summary>
    public ObservableCollection<ProcurementRowViewModel> ToBuy { get; } = [];

    /// <summary>Materials already covered by stock.</summary>
    public ObservableCollection<ProcurementRowViewModel> Covered { get; } = [];

    /// <summary>Price side choices.</summary>
    public IReadOnlyList<string> PriceSideOptions { get; } = ["卖价", "买价"];

    /// <summary>Selected price side.</summary>
    [ObservableProperty]
    public partial string SelectedPriceSide { get; set; } = "卖价";

    /// <summary>Hub source choices.</summary>
    public IReadOnlyList<string> HubOptions { get; } = ["吉他", "艾玛", "多迪谢", "伦斯", "赫克"];

    /// <summary>Selected hub.</summary>
    [ObservableProperty]
    public partial string SelectedHub { get; set; } = "吉他";

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Total cost line.</summary>
    [ObservableProperty]
    public partial string TotalCostText { get; set; } = "—";

    /// <summary>Total volume line.</summary>
    [ObservableProperty]
    public partial string TotalVolumeText { get; set; } = "—";

    /// <summary>Transient copy feedback text.</summary>
    [ObservableProperty]
    public partial string CopyHintText { get; set; } = string.Empty;

    /// <summary>Number of ready plans that can be completed.</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasReadyPlans))]
    [NotifyPropertyChangedFor(nameof(CompleteReadyLabel))]
    public partial int ReadyPlanCount { get; set; }

    public bool HasReadyPlans => ReadyPlanCount > 0;

    public string CompleteReadyLabel => $"全部下线 ({ReadyPlanCount})";

    public bool HasToBuy => ToBuy.Count > 0;

    public bool HasCovered => Covered.Count > 0;

    public bool IsAllEmpty => ToBuy.Count == 0 && Covered.Count == 0;

    private bool _loaded;

    partial void OnSelectedHubChanged(string value)
    {
        if (_loaded)
        {
            Reload();
        }
    }

    partial void OnSelectedPriceSideChanged(string value)
    {
        if (_loaded)
        {
            Reload();
        }
    }

    /// <summary>Load once on first display (idempotent).</summary>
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
    [RelayCommand]
    public void Reload()
    {
        ToBuy.Clear();
        Covered.Clear();

        if (_query is null)
        {
            StatusText = "数据库不可用：请检查数据目录";
            NotifySectionFlags();
            return;
        }

        try
        {
            var regionId = HubRegionMap.TryGetValue(SelectedHub, out var rid) ? rid : 10000002;
            var result = _query.Build(regionId);

            foreach (var row in result.Rows)
            {
                var vm = new ProcurementRowViewModel(row);
                if (vm.NeedsBuying)
                {
                    ToBuy.Add(vm);
                }
                else
                {
                    Covered.Add(vm);
                }
            }

            RecalculateTotals();
            RefreshReadyPlanCount();

            StatusText = result.PlanCount == 0
                ? "没有需要备料的计划。"
                : $"{result.PlanCount} 条在产计划 → {ToBuy.Count} 项待采购（{SelectedHub} / {SelectedPriceSide}）";
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "读取失败：" + ex.Message;
        }

        NotifySectionFlags();
    }

    /// <summary>Recompute totals after inline quantity edit or temporary row removal.</summary>
    public void RecalculateTotals()
    {
        var totalCost = ToBuy.Sum(r => r.TotalAmount);
        var totalVolume = ToBuy.Sum(r => r.TotalVolume);
        TotalCostText = totalCost.ToString("N0", CultureInfo.InvariantCulture) + " ISK";
        TotalVolumeText = totalVolume.ToString("N1", CultureInfo.InvariantCulture) + " m³";
    }

    /// <summary>Temporarily remove a row from the pending list.</summary>
    public void RemoveRowTemporary(ProcurementRowViewModel? row)
    {
        if (row is null)
        {
            return;
        }

        ToBuy.Remove(row);
        RecalculateTotals();
        NotifySectionFlags();
        StatusText = $"已临时移除：{row.Name}（刷新计算可恢复）";
    }

    /// <summary>Add all pending procurement items into default hangar inventory.</summary>
    [RelayCommand]
    public void AddAllToInventory()
    {
        if (_inventoryCommand is null)
        {
            StatusText = "仓库写入服务不可用。";
            return;
        }

        var items = ToBuy.Where(r => r.ToBuy > 0).ToList();
        if (items.Count == 0)
        {
            StatusText = "没有需要入库的待采购项。";
            return;
        }

        var added = 0;
        foreach (var row in items)
        {
            var qty = (long)Math.Ceiling(row.ToBuy);
            if (qty <= 0)
            {
                continue;
            }

            var res = _inventoryCommand.AddItem(1, row.TypeId, qty, row.Price);
            if (res.Ok)
            {
                added++;
            }
        }

        _changeFeed?.Publish(ChangeTopic.Inventory);
        _changeFeed?.Publish(ChangeTopic.Plans);
        Reload();
        StatusText = $"已增量入库 {added} 种材料到默认机库。";
    }

    /// <summary>Parse EVE wallet transaction clipboard text and add matched materials to inventory.</summary>
    public void ImportFromWalletText(string? clipboardText)
    {
        if (_inventoryCommand is null)
        {
            StatusText = "仓库写入服务不可用。";
            return;
        }

        if (string.IsNullOrWhiteSpace(clipboardText))
        {
            StatusText = "剪贴板为空，请先复制 EVE 钱包交易记录。";
            return;
        }

        var byName = ToBuy
            .GroupBy(r => r.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => g.First(), StringComparer.OrdinalIgnoreCase);

        var matched = 0;
        foreach (var rawLine in clipboardText.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries))
        {
            var parts = rawLine.Split('\t', StringSplitOptions.TrimEntries);
            if (parts.Length < 2)
            {
                continue;
            }

            ProcurementRowViewModel? target = null;
            long qty = 0;

            foreach (var part in parts)
            {
                if (target is null && byName.TryGetValue(part.TrimEnd('*'), out var found))
                {
                    target = found;
                    continue;
                }

                var cleaned = part.Replace(",", string.Empty, StringComparison.Ordinal).Replace(" ", string.Empty, StringComparison.Ordinal);
                if (long.TryParse(cleaned, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsedQty) && parsedQty > 0)
                {
                    qty = parsedQty;
                }
            }

            if (target is not null && qty > 0)
            {
                var res = _inventoryCommand.AddItem(1, target.TypeId, qty, target.Price);
                if (res.Ok)
                {
                    matched++;
                }
            }
        }

        if (matched > 0)
        {
            _changeFeed?.Publish(ChangeTopic.Inventory);
            _changeFeed?.Publish(ChangeTopic.Plans);
            Reload();
            StatusText = $"已从钱包记录入库 {matched} 项材料。";
        }
        else
        {
            StatusText = "未在剪贴板中匹配到待采购材料。";
        }
    }

    /// <summary>Complete all ready plans directly from procurement window.</summary>
    [RelayCommand]
    public void CompleteAllReady()
    {
        if (_planExecution is null || _planQuery is null)
        {
            StatusText = "下线服务不可用。";
            return;
        }

        var readyIds = _planQuery.ListAll()
            .Where(p => string.Equals(p.Status, "ready", StringComparison.OrdinalIgnoreCase))
            .Select(p => p.Id)
            .ToList();

        var completed = 0;
        foreach (var id in readyIds)
        {
            if (_planExecution.Complete(id).Ok)
            {
                completed++;
            }
        }

        _changeFeed?.Publish(ChangeTopic.Plans);
        Reload();
        StatusText = completed > 0 ? $"已全部下线 {completed} 条计划。" : "当前没有可下线计划。";
    }

    /// <summary>Show copy feedback for 3 seconds.</summary>
    public async Task ShowCopyHintAsync(string message)
    {
        _hintCts?.Cancel();
        _hintCts?.Dispose();
        _hintCts = new CancellationTokenSource();
        var token = _hintCts.Token;

        CopyHintText = message;
        try
        {
            await Task.Delay(3000, token);
            CopyHintText = string.Empty;
        }
        catch (OperationCanceledException)
        {
        }
    }

    private void RefreshReadyPlanCount()
    {
        if (_planQuery is null)
        {
            ReadyPlanCount = 0;
            return;
        }

        ReadyPlanCount = _planQuery.ListAll()
            .Count(p => string.Equals(p.Status, "ready", StringComparison.OrdinalIgnoreCase));
    }

    private void NotifySectionFlags()
    {
        OnPropertyChanged(nameof(HasToBuy));
        OnPropertyChanged(nameof(HasCovered));
        OnPropertyChanged(nameof(IsAllEmpty));
    }

    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;

    public void Dispose()
    {
        _hintCts?.Cancel();
        _hintCts?.Dispose();
    }
}
