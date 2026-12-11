using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Presentation.Pricing;
using Eve.Presentation.Services;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Pages;

/// <summary>ViewModel for Page 2: 估价 (EstimatePage).</summary>
public sealed partial class EstimatePageViewModel : ViewModelBase
{
    private readonly IDialogService? _dialogs;

    /// <summary>Creates the estimate page ViewModel.</summary>
    /// <param name="pricing">Underlying pricing ViewModel.</param>
    /// <param name="dialogs">Optional dialog service for lightweight prompts.</param>
    public EstimatePageViewModel(PricingViewModel pricing, IDialogService? dialogs = null)
    {
        ArgumentNullException.ThrowIfNull(pricing);
        Pricing = pricing;
        _dialogs = dialogs;
        Columns = BuildColumns();
        ContextMenuItems =
        [
            new EveContextMenuItem("修改数量...", EditSelectedQuantityWithDialogCommand),
            new EveContextMenuItem("数量 ×2", Pricing.DoubleSelectedQuantityCommand),
            new EveContextMenuItem("数量 ×10", Pricing.TenTimesSelectedQuantityCommand),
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

    /// <summary>Inline quantity editor visibility.</summary>
    [ObservableProperty]
    public partial bool IsQtyEditorOpen { get; set; }

    /// <summary>Inline quantity editor text.</summary>
    [ObservableProperty]
    public partial string QtyEditorText { get; set; } = string.Empty;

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
        new("Icon", "图标", nameof(AppraisalLineViewModel.TypeId), nameof(AppraisalLineViewModel.TypeId), 50, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center, Kind: EveColumnKind.TypeIcon),
        new("Name", "名字", nameof(AppraisalLineViewModel.Name), nameof(AppraisalLineViewModel.Name), 160, EveColumnWidthMode.Star),
        new("Quantity", "数量", nameof(AppraisalLineViewModel.Quantity), nameof(AppraisalLineViewModel.QuantityValue), 70, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("UnitPrice", "单价", nameof(AppraisalLineViewModel.UnitPrice), nameof(AppraisalLineViewModel.UnitPriceValue), 110, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("SellTotal", "卖价合计", nameof(AppraisalLineViewModel.TotalLine), nameof(AppraisalLineViewModel.TotalValue), 120, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("BuyTotal", "买价合计", nameof(AppraisalLineViewModel.BuyTotal), nameof(AppraisalLineViewModel.BuyTotalValue), 120, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentRed", IsNumeric: true),
        new("Volume", "体积 m³", nameof(AppraisalLineViewModel.Volume), nameof(AppraisalLineViewModel.VolumeValue), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("RefineValue", "精炼价值", nameof(AppraisalLineViewModel.RefineTotal), nameof(AppraisalLineViewModel.RefineTotalValue), 120, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
    ];
}
