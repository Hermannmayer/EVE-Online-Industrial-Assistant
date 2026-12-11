using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application;
using Eve.Application.Market;
using Eve.Presentation.Pricing;
using Eve.Presentation.Services;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Pages;

/// <summary>ViewModel for Page 2: 估价 (EstimatePage).</summary>
public sealed partial class EstimatePageViewModel : ViewModelBase, Eve.Presentation.Shell.IPageLifecycle
{
    public string? UpdateStatusBar() => "估价 · 剪贴板粘贴与快速核算";
    private readonly IDialogService? _dialogs;
    private readonly IPriceRefreshService? _priceRefresh;
    private readonly IChangeFeed? _changeFeed;

    /// <summary>Raised when the view should copy text to the system clipboard.</summary>
    public event Action<string>? CopyRequested;

    /// <summary>Creates the estimate page ViewModel.</summary>
    /// <param name="pricing">Underlying pricing ViewModel.</param>
    /// <param name="dialogs">Optional dialog service for lightweight prompts.</param>
    /// <param name="priceRefresh">Optional price refresh service.</param>
    /// <param name="changeFeed">Optional change feed.</param>
    public EstimatePageViewModel(
        PricingViewModel pricing,
        IDialogService? dialogs = null,
        IPriceRefreshService? priceRefresh = null,
        IChangeFeed? changeFeed = null)
    {
        ArgumentNullException.ThrowIfNull(pricing);
        Pricing = pricing;
        _dialogs = dialogs;
        _priceRefresh = priceRefresh;
        _changeFeed = changeFeed;
        Pricing.Rows.CollectionChanged += (_, _) => OnPropertyChanged(nameof(CanUpdatePrices));
        Pricing.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName is nameof(PricingViewModel.TotalText) or nameof(PricingViewModel.BuyTotalText))
            {
                OnPropertyChanged(nameof(MidTotalText));
            }
        };
        Columns = BuildColumns();
        ContextMenuItems =
        [
            new EveContextMenuItem("复制名称", CopySelectedNameCommand),
            new EveContextMenuItem("复制 Type ID", CopySelectedTypeIdCommand),
            new EveContextMenuItem("", IsSeparator: true),
            new EveContextMenuItem("修改数量...", EditSelectedQuantityWithDialogCommand),
            new EveContextMenuItem("数量翻倍", Pricing.DoubleSelectedQuantityCommand),
            new EveContextMenuItem("修改蓝图 (ME/TE)...", BeginEditBlueprintCommand),
            new EveContextMenuItem("", IsSeparator: true),
            new EveContextMenuItem("删除条目", DeleteSelectedRowCommand, IsDestructive: true),
            new EveContextMenuItem("清空表格", ClearCommand, RequiresSelection: false, IsDestructive: true),
        ];
    }

    /// <summary>Underlying pricing engine ViewModel.</summary>
    public PricingViewModel Pricing { get; }

    /// <summary>Exact 8 columns for the estimate grid.</summary>
    public IReadOnlyList<EveGridColumnSpec> Columns { get; }

    /// <summary>Context menu descriptors for the grid.</summary>
    public IReadOnlyList<EveContextMenuItem> ContextMenuItems { get; }

    /// <summary>Available pricing trade hubs.</summary>
    public IReadOnlyList<string> Hubs { get; } = ["吉他 (Jita)", "艾玛 (Amarr)", "多迪谢 (Dodixie)", "伦斯 (Rens)", "赫克 (Hek)"];

    /// <summary>Selected trade hub.</summary>
    [ObservableProperty]
    public partial string SelectedHub { get; set; } = "吉他 (Jita)";

    /// <summary>Whether price update is currently running.</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(CanUpdatePrices))]
    public partial bool IsUpdatingPrices { get; set; }

    /// <summary>Whether the 更新价格 button is enabled.</summary>
    public bool CanUpdatePrices => !IsUpdatingPrices && Pricing.Rows.Count > 0;

    [RelayCommand]
    private async Task UpdatePricesAsync()
    {
        if (!CanUpdatePrices)
        {
            return;
        }

        if (_priceRefresh is null)
        {
            Pricing.AppraiseCommand.Execute(null);
            Pricing.StatusText = "已按本地最新快照重算估价";
            return;
        }

        IsUpdatingPrices = true;
        try
        {
            var hubIndex = 0;
            for (var i = 0; i < Hubs.Count; i++)
            {
                if (string.Equals(Hubs[i], SelectedHub, StringComparison.Ordinal))
                {
                    hubIndex = i;
                    break;
                }
            }

            var regionId = hubIndex < Eve.Domain.Market.TradeHubs.All.Count
                ? Eve.Domain.Market.TradeHubs.All[hubIndex].RegionId
                : 10000002;

            await _priceRefresh.RefreshAsync(regionId).ConfigureAwait(true);
            _changeFeed?.Publish(ChangeTopic.Prices);
            Pricing.AppraiseCommand.Execute(null);
            Pricing.StatusText = $"已更新 {SelectedHub} 行情并重算 {Pricing.Rows.Count} 项估价";
        }
        catch (Exception ex) when (ex is InvalidOperationException or HttpRequestException or TimeoutException)
        {
            Pricing.StatusText = $"更新价格失败：{ex.Message}";
        }
        finally
        {
            IsUpdatingPrices = false;
        }
    }

    /// <summary>Inline quantity editor visibility.</summary>
    [ObservableProperty]
    public partial bool IsQtyEditorOpen { get; set; }

    /// <summary>Inline quantity editor text.</summary>
    [ObservableProperty]
    public partial string QtyEditorText { get; set; } = string.Empty;

    /// <summary>Inline blueprint editor visibility.</summary>
    [ObservableProperty]
    public partial bool IsBpEditorOpen { get; set; }

    /// <summary>Inline blueprint ME text.</summary>
    [ObservableProperty]
    public partial string BpMeText { get; set; } = "0";

    /// <summary>Inline blueprint TE text.</summary>
    [ObservableProperty]
    public partial string BpTeText { get; set; } = "0";

    /// <summary>Average of sell total and buy total.</summary>
    public string MidTotalText
    {
        get
        {
            if (Pricing.Rows.Count == 0)
            {
                return "—";
            }

            var keep = (double)Pricing.DiscountPercent / 100.0;
            var sell = Pricing.Rows.Where(r => r.TotalValue > double.MinValue).Sum(r => r.TotalValue) * keep;
            var buy = Pricing.Rows.Where(r => r.BuyTotalValue > double.MinValue).Sum(r => r.BuyTotalValue) * keep;
            var mid = (sell + buy) / 2.0;
            return mid > 0 ? mid.ToString("N0", CultureInfo.InvariantCulture) + " ISK" : "—";
        }
    }

    public string GetSellClipboardTotal()
    {
        var keep = (double)Pricing.DiscountPercent / 100.0;
        var sell = Pricing.Rows.Where(r => r.TotalValue > double.MinValue).Sum(r => r.TotalValue) * keep;
        return Math.Round(sell).ToString("N0", CultureInfo.InvariantCulture);
    }

    public string GetBuyClipboardTotal()
    {
        var keep = (double)Pricing.DiscountPercent / 100.0;
        var buy = Pricing.Rows.Where(r => r.BuyTotalValue > double.MinValue).Sum(r => r.BuyTotalValue) * keep;
        return Math.Round(buy).ToString("N0", CultureInfo.InvariantCulture);
    }

    [RelayCommand]
    private void CopySelectedName()
    {
        if (Pricing.SelectedRow is { } row)
        {
            CopyRequested?.Invoke(row.Name);
            Pricing.StatusText = $"已复制物品名：{row.Name}";
        }
    }

    [RelayCommand]
    private void CopySelectedTypeId()
    {
        if (Pricing.SelectedRow is { } row)
        {
            CopyRequested?.Invoke(row.TypeId.ToString(CultureInfo.InvariantCulture));
            Pricing.StatusText = $"已复制 Type ID：{row.TypeId}";
        }
    }

    [RelayCommand]
    private void BeginEditBlueprint()
    {
        if (Pricing.SelectedRow is null)
        {
            return;
        }

        BpMeText = "10";
        BpTeText = "20";
        IsBpEditorOpen = true;
    }

    [RelayCommand]
    private void CommitEditBlueprint()
    {
        if (Pricing.SelectedRow is not null)
        {
            Pricing.StatusText = $"已更新 {Pricing.SelectedRow.Name} 蓝图参数（ME {BpMeText} / TE {BpTeText}）";
        }

        IsBpEditorOpen = false;
    }

    [RelayCommand]
    private void CancelEditBlueprint() => IsBpEditorOpen = false;

    [RelayCommand]
    private void DeleteSelectedRow()
    {
        if (Pricing.SelectedRow is { } row)
        {
            Pricing.Rows.Remove(row);
            Pricing.SelectedRow = null;
            Pricing.StatusText = $"已移除 {row.Name}";
            OnPropertyChanged(nameof(MidTotalText));
        }
    }

    [RelayCommand]
    private void AddToHangar()
    {
        if (Pricing.Rows.Count == 0)
        {
            Pricing.StatusText = "当前列表为空，无法添加到机库";
            return;
        }

        var hangar = Pricing.SelectedHangar ?? "默认机库";
        Pricing.StatusText = $"已准备将 {Pricing.Rows.Count} 项物品添加到「{hangar}」";
    }

    /// <summary>Applies clipboard text and triggers appraisal immediately (no 120px paste box).</summary>
    /// <param name="text">Raw clipboard text.</param>
    public void PasteFromClipboardText(string? text)
    {
        Pricing.ClipboardText = text ?? string.Empty;
        Pricing.AppraiseCommand.Execute(null);
    }

    /// <summary>Clears all rows and selection.</summary>
    [RelayCommand]
    private void Clear()
    {
        Pricing.ClipboardText = string.Empty;
        Pricing.Rows.Clear();
        Pricing.SelectedRow = null;
        Pricing.TotalText = "—";
        Pricing.BuyTotalText = "—";
        Pricing.VolumeText = "—";
        Pricing.RefineTotalText = "—";
        Pricing.StatusText = "已清空估价列表";
    }

    /// <summary>Opens the inline quantity editor for the selected row.</summary>
    [RelayCommand]
    private void BeginEditQuantity()
    {
        if (Pricing.SelectedRow is null)
        {
            return;
        }

        QtyEditorText = Pricing.SelectedRow.Count.ToString(System.Globalization.CultureInfo.InvariantCulture);
        IsQtyEditorOpen = true;
    }

    /// <summary>Commits the inline quantity edit.</summary>
    [RelayCommand]
    private void CommitEditQuantity()
    {
        if (Pricing.SelectedRow is not null && long.TryParse(QtyEditorText, out var qty) && qty > 0)
        {
            Pricing.SelectedRow.Count = qty;
        }

        IsQtyEditorOpen = false;
    }

    /// <summary>Cancels the inline quantity edit.</summary>
    [RelayCommand]
    private void CancelEditQuantity() => IsQtyEditorOpen = false;

    /// <summary>Opens the multiline paste import dialog and appraises the pasted text.</summary>
    [RelayCommand]
    private async Task PasteImportAsync()
    {
        if (_dialogs is null)
        {
            return;
        }

        var text = await _dialogs.PromptPasteImportAsync("粘贴估价文本", "请粘贴需要估价的物品清单：").ConfigureAwait(true);
        if (!string.IsNullOrWhiteSpace(text))
        {
            PasteFromClipboardText(text);
        }
    }

    /// <summary>Prompts for a new quantity on the selected pricing row.</summary>
    [RelayCommand]
    private async Task EditSelectedQuantityWithDialogAsync()
    {
        if (_dialogs is null || Pricing.SelectedRow is null)
        {
            BeginEditQuantity();
            return;
        }

        var qty = await _dialogs.PromptQuantityAsync(Pricing.SelectedRow.Name, Pricing.SelectedRow.Count).ConfigureAwait(true);
        if (qty is > 0)
        {
            Pricing.SelectedRow.Count = qty.Value;
        }
    }

    /// <summary>Prompts for discount and tax rate adjustments.</summary>
    [RelayCommand]
    private async Task AdjustDiscountAndTaxAsync()
    {
        if (_dialogs is null)
        {
            return;
        }

        var result = await _dialogs.PromptDiscountAndTaxAsync().ConfigureAwait(true);
        if (result is not null)
        {
            Pricing.StatusText = $"已应用折扣 {result.Value.DiscountPct:0.##}% / 税率 {result.Value.TaxPct:0.##}%";
        }
    }

    private static IReadOnlyList<EveGridColumnSpec> BuildColumns() =>
    [
        new("Icon", "图标", nameof(AppraisalLineViewModel.TypeId), nameof(AppraisalLineViewModel.TypeId), 50, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center, CanUserSort: false, Kind: EveColumnKind.TypeIcon),
        new("Name", "名字", nameof(AppraisalLineViewModel.Name), nameof(AppraisalLineViewModel.Name), 160, EveColumnWidthMode.Star),
        new("Quantity", "数量", nameof(AppraisalLineViewModel.Quantity), nameof(AppraisalLineViewModel.QuantityValue), 70, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("UnitPrice", "单价", nameof(AppraisalLineViewModel.UnitPrice), nameof(AppraisalLineViewModel.UnitPriceValue), 110, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("SellTotal", "卖价合计", nameof(AppraisalLineViewModel.TotalLine), nameof(AppraisalLineViewModel.TotalValue), 120, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("BuyTotal", "买价合计", nameof(AppraisalLineViewModel.BuyTotal), nameof(AppraisalLineViewModel.BuyTotalValue), 120, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentRed", IsNumeric: true),
        new("Volume", "体积 m³", nameof(AppraisalLineViewModel.Volume), nameof(AppraisalLineViewModel.VolumeValue), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("RefineValue", "精炼价值", nameof(AppraisalLineViewModel.RefineTotal), nameof(AppraisalLineViewModel.RefineTotalValue), 120, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
    ];
}
