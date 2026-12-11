using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application;
using Eve.Application.Commands;
using Eve.Application.Queries;
using Eve.Presentation.Assets;
using Eve.Presentation.Blueprints;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Inventory;
using Eve.Presentation.Services;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Pages;

/// <summary>ViewModel for Page 7: 仓库管理 (StoragePage).</summary>
public sealed partial class StoragePageViewModel : ViewModelBase, Eve.Presentation.Shell.IPageLifecycle
{
    public string? UpdateStatusBar() => "仓库管理 · 机库库存与蓝图库";

    public Task OnShownAsync(CancellationToken ct = default) => EnsureLoadedAsync();

    /// <summary>机库设置关闭后强制重载机库与仓库视图。</summary>
    public async Task ReloadHangarsAsync()
    {
        Inventory.Reload();
        await EnsureLoadedAsync().ConfigureAwait(true);
    }
    private readonly IHangarConfigRepository? _hangarRepo;
    private readonly IDialogService? _dialogs;
    private readonly IResearchCostQuery? _researchCostQuery;
    private readonly AssetViewModel? _assetVm;
    private readonly IInventoryCommand? _inventoryCommand;
    private readonly IInventoryImportService? _importService;
    private readonly IBlueprintSyncCommand? _blueprintSync;
    private readonly IPlanRepository? _planRepo;
    private readonly IChangeFeed? _changeFeed;

    /// <summary>Creates the storage page ViewModel.</summary>
    public StoragePageViewModel(
        InventoryViewModel inventory,
        BlueprintLibraryViewModel blueprints,
        IHangarConfigRepository? hangarRepo = null,
        IDialogService? dialogs = null,
        IResearchCostQuery? researchCostQuery = null,
        AssetViewModel? assetVm = null,
        IInventoryCommand? inventoryCommand = null,
        IInventoryImportService? importService = null,
        IBlueprintSyncCommand? blueprintSync = null,
        IPlanRepository? planRepo = null,
        IChangeFeed? changeFeed = null)
    {
        ArgumentNullException.ThrowIfNull(inventory);
        ArgumentNullException.ThrowIfNull(blueprints);

        Inventory = inventory;
        Blueprints = blueprints;
        _hangarRepo = hangarRepo;
        _dialogs = dialogs;
        _researchCostQuery = researchCostQuery;
        _assetVm = assetVm;
        _inventoryCommand = inventoryCommand;
        _importService = importService;
        _blueprintSync = blueprintSync;
        _planRepo = planRepo;
        _changeFeed = changeFeed;

        InventoryColumns = BuildInventoryColumns();
        InventoryContextMenu = BuildInventoryContextMenu();
        BlueprintColumns = BuildBlueprintColumns();
        BlueprintContextMenu = BuildBlueprintContextMenu();

        Inventory.Rows.CollectionChanged += (_, _) => RefreshInventorySummary();
        Blueprints.Rows.CollectionChanged += (_, _) => OnPropertyChanged(nameof(BlueprintCountText));

        InventorySelectedItems.CollectionChanged += (_, _) =>
        {
            Inventory.SelectedRows = InventorySelectedItems.OfType<InventoryRowViewModel>().ToList();
        };
        BlueprintSelectedItems.CollectionChanged += (_, _) =>
        {
            Blueprints.SelectedRows = BlueprintSelectedItems.OfType<BlueprintRowViewModel>().ToList();
        };
    }

    /// <summary>Multi-selection list bound to the inventory grid.</summary>
    public ObservableCollection<object> InventorySelectedItems { get; } = [];

    /// <summary>Multi-selection list bound to the blueprint grid.</summary>
    public ObservableCollection<object> BlueprintSelectedItems { get; } = [];

    /// <summary>Inventory child ViewModel.</summary>
    public InventoryViewModel Inventory { get; }

    /// <summary>Blueprint library child ViewModel.</summary>
    public BlueprintLibraryViewModel Blueprints { get; }

    /// <summary>Shared hangar list across both tabs.</summary>
    public ObservableCollection<string> SharedHangars { get; } = ["全部机库"];

    /// <summary>Selected shared hangar.</summary>
    [ObservableProperty]
    public partial string SelectedSharedHangar { get; set; } = "全部机库";

    /// <summary>0 = 物品库存, 1 = 蓝图库.</summary>
    [ObservableProperty]
    public partial int ActiveTabIndex { get; set; }

    /// <summary>Whether the inventory tab is active.</summary>
    public bool IsInventoryTab => ActiveTabIndex == 0;

    /// <summary>Whether the blueprint library tab is active.</summary>
    public bool IsBlueprintTab => ActiveTabIndex == 1;

    /// <summary>10 columns matching <see cref="V1TableColumns.Inventory"/>.</summary>
    public IReadOnlyList<EveGridColumnSpec> InventoryColumns { get; }

    /// <summary>Context menu for inventory rows (updated dynamically with hangars).</summary>
    [ObservableProperty]
    public partial IReadOnlyList<EveContextMenuItem> InventoryContextMenu { get; set; }

    public int InventoryItemCount => Inventory.Rows.Count;

    [ObservableProperty]
    public partial string InventoryTotalMarketText { get; set; } = "0 ISK";

    [ObservableProperty]
    public partial string InventoryTotalCostText { get; set; } = "0 ISK";

    [ObservableProperty]
    public partial string InventoryTotalProfitText { get; set; } = "0 ISK";

    public string BlueprintCountText => $"共 {Blueprints.Rows.Count} 张蓝图";

    public IReadOnlyList<string> BpMarketGroupFilters { get; } =
        ["全部分类", "舰船", "装备与改装件", "无人机", "弹药与脚本", "建筑与组件"];

    [ObservableProperty]
    public partial string SelectedBpMarketGroupFilter { get; set; } = "全部分类";

    [ObservableProperty]
    public partial string BlueprintSearchText { get; set; } = string.Empty;

    private void RefreshInventorySummary()
    {
        var totalMarket = Inventory.Rows.Sum(r => Math.Max(0, r.SellValueValue));
        var totalCost = Inventory.Rows.Sum(r => Math.Max(0, r.CostPriceValue * r.QuantityValue));
        var profit = totalMarket - totalCost;

        OnPropertyChanged(nameof(InventoryItemCount));
        InventoryTotalMarketText = totalMarket.ToString("N0", CultureInfo.InvariantCulture) + " ISK";
        InventoryTotalCostText = totalCost.ToString("N0", CultureInfo.InvariantCulture) + " ISK";
        InventoryTotalProfitText = profit.ToString("+#,##0;-#,##0;0", CultureInfo.InvariantCulture) + " ISK";
    }

    /// <summary>14 columns matching <see cref="V1TableColumns.Blueprint"/>.</summary>
    public IReadOnlyList<EveGridColumnSpec> BlueprintColumns { get; }

    /// <summary>11-item context menu for blueprint rows.</summary>
    public IReadOnlyList<EveContextMenuItem> BlueprintContextMenu { get; }

    /// <summary>Blueprint type filter choices.</summary>
    public IReadOnlyList<string> BpTypeFilters { get; } = ["全部类型", "BPO 原图", "BPC 拷贝"];

    /// <summary>Selected blueprint type filter.</summary>
    [ObservableProperty]
    public partial string SelectedBpTypeFilter { get; set; } = "全部类型";

    /// <summary>Blueprint tech level filter choices.</summary>
    public IReadOnlyList<string> BpTechFilters { get; } = ["全部等级", "T1", "T2", "势力"];

    /// <summary>Selected blueprint tech level filter.</summary>
    [ObservableProperty]
    public partial string SelectedBpTechFilter { get; set; } = "全部等级";

    /// <summary>Blueprint status filter choices.</summary>
    public IReadOnlyList<string> BpStatusFilters { get; } = ["全部状态", "空闲", "使用中"];

    /// <summary>Selected blueprint status filter.</summary>
    [ObservableProperty]
    public partial string SelectedBpStatusFilter { get; set; } = "全部状态";

    /// <summary>Price hub options for the blueprint 2-line reference bar.</summary>
    public IReadOnlyList<string> PriceHubChoices { get; } = ["Jita", "Amarr", "Dodixie", "Rens", "Hek"];

    /// <summary>Price side options for the blueprint 2-line reference bar.</summary>
    public IReadOnlyList<string> PriceSideChoices { get; } = ["卖一", "买一"];

    /// <summary>Selected material valuation hub.</summary>
    [ObservableProperty]
    public partial string MaterialPriceHub { get; set; } = "Jita";

    /// <summary>Selected material valuation side.</summary>
    [ObservableProperty]
    public partial string MaterialPriceSide { get; set; } = "卖一";

    /// <summary>Selected product valuation hub.</summary>
    [ObservableProperty]
    public partial string ProductPriceHub { get; set; } = "Jita";

    /// <summary>Selected product valuation side.</summary>
    [ObservableProperty]
    public partial string ProductPriceSide { get; set; } = "卖一";

    /// <summary>Switches to 物品库存 tab.</summary>
    [RelayCommand]
    private void SelectInventoryTab()
    {
        ActiveTabIndex = 0;
        Inventory.EnsureLoaded();
    }

    /// <summary>Switches to 蓝图库 tab.</summary>
    [RelayCommand]
    private void SelectBlueprintTab()
    {
        ActiveTabIndex = 1;
        Blueprints.EnsureLoaded();
    }

    /// <summary>Loads shared hangars and active tab data.</summary>
    public async Task EnsureLoadedAsync()
    {
        if (_hangarRepo is not null && SharedHangars.Count <= 1)
        {
            var hangars = await _hangarRepo.ListAllAsync().ConfigureAwait(true);
            foreach (var h in hangars)
            {
                if (!SharedHangars.Contains(h.Name))
                {
                    SharedHangars.Add(h.Name);
                }
            }

            InventoryContextMenu = BuildInventoryContextMenu();
        }

        Inventory.EnsureLoaded();
        if (IsBlueprintTab)
        {
            Blueprints.EnsureLoaded();
        }
    }

    partial void OnActiveTabIndexChanged(int value)
    {
        OnPropertyChanged(nameof(IsInventoryTab));
        OnPropertyChanged(nameof(IsBlueprintTab));
    }

    private static IReadOnlyList<EveGridColumnSpec> BuildInventoryColumns() =>
    [
        new("Icon", "图标", nameof(InventoryRowViewModel.TypeId), nameof(InventoryRowViewModel.TypeId), 42, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center, Kind: EveColumnKind.TypeIcon),
        new("Name", "名称", nameof(InventoryRowViewModel.Name), nameof(InventoryRowViewModel.Name), 160, EveColumnWidthMode.Star),
        new("Quantity", "库存数量", nameof(InventoryRowViewModel.QuantityText), nameof(InventoryRowViewModel.QuantityValue), 95, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("CostPrice", "单个成本记录", nameof(InventoryRowViewModel.CostPriceText), nameof(InventoryRowViewModel.CostPriceValue), 115, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("PlannedUsage", "规划占用", nameof(InventoryRowViewModel.PlannedUsageText), nameof(InventoryRowViewModel.PlannedUsageValue), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("PlannedRemaining", "规划剩余", nameof(InventoryRowViewModel.PlannedRemainingText), nameof(InventoryRowViewModel.PlannedRemainingValue), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Shortfall", "缺口", nameof(InventoryRowViewModel.ShortfallText), nameof(InventoryRowViewModel.ShortfallValue), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentRed", IsNumeric: true),
        new("LockedCapital", "占用资金", nameof(InventoryRowViewModel.LockedCapitalText), nameof(InventoryRowViewModel.LockedCapitalValue), 115, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("SellValue", "按卖单总价值", nameof(InventoryRowViewModel.SellValueText), nameof(InventoryRowViewModel.SellValueValue), 120, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("ValueReliable", "估值可信", nameof(InventoryRowViewModel.ValueReliableText), nameof(InventoryRowViewModel.ValueReliableText), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Left),
    ];

    private IReadOnlyList<EveContextMenuItem> BuildInventoryContextMenu()
    {
        var moveChildren = SharedHangars
            .Where(h => !string.Equals(h, "全部机库", StringComparison.Ordinal))
            .Select(h => new EveContextMenuItem(h, MoveInventoryToSpecificHangarCommand, CommandParameter: h, SupportsMultiSelect: true))
            .ToList();

        return
        [
            new("编辑数量", EditInventoryQuantityCommand),
            new("批量设置成本价…", OpenBatchCostPriceDialogCommand, SupportsMultiSelect: true),
            new("查看物品详情", Inventory.ReloadCommand),
            moveChildren.Count > 0
                ? new("移动到", Children: moveChildren, SupportsMultiSelect: true)
                : new("移动到其他机库", MoveInventoryToHangarCommand, SupportsMultiSelect: true),
            new("复制物品名称", PickInventoryExportFormatCommand, SupportsMultiSelect: true),
            new(string.Empty, IsSeparator: true),
            new("删除选中物品", DeleteInventoryItemCommand, IsDestructive: true, SupportsMultiSelect: true),
        ];
    }

    private static IReadOnlyList<EveGridColumnSpec> BuildBlueprintColumns() =>
    [
        new("Icon", "图标", nameof(BlueprintRowViewModel.BlueprintTypeId), nameof(BlueprintRowViewModel.BlueprintTypeId), 42, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center, Kind: EveColumnKind.TypeIcon),
        new("Name", "名称", nameof(BlueprintRowViewModel.Name), nameof(BlueprintRowViewModel.Name), 160, EveColumnWidthMode.Star),
        new("Type", "类型", nameof(BlueprintRowViewModel.TypeText), nameof(BlueprintRowViewModel.TypeText), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Me", "材料等级", nameof(BlueprintRowViewModel.MeLevelText), nameof(BlueprintRowViewModel.MeLevelValue), 72, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Te", "时间等级", nameof(BlueprintRowViewModel.TeLevelText), nameof(BlueprintRowViewModel.TeLevelValue), 72, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Product", "产物名称", nameof(BlueprintRowViewModel.ProductName), nameof(BlueprintRowViewModel.ProductName), 130, EveColumnWidthMode.Pixel),
        new("CraftTime", "制造时间", nameof(BlueprintRowViewModel.CraftTimeText), nameof(BlueprintRowViewModel.CraftTimeText), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
        new("Runs", "流程数量", nameof(BlueprintRowViewModel.RunsText), nameof(BlueprintRowViewModel.RunsValue), 78, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("MaterialCost", "材料成本", nameof(BlueprintRowViewModel.MaterialCostText), nameof(BlueprintRowViewModel.MaterialCostValue), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Revenue", "销售收入", nameof(BlueprintRowViewModel.RevenueText), nameof(BlueprintRowViewModel.RevenueValue), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("ProfitPerRun", "每流程利润", nameof(BlueprintRowViewModel.ProfitPerRunText), nameof(BlueprintRowViewModel.ProfitPerRunValue), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("Margin", "利润率", nameof(BlueprintRowViewModel.MarginText), nameof(BlueprintRowViewModel.MarginValue), 78, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Status", "状态", nameof(BlueprintRowViewModel.Status), nameof(BlueprintRowViewModel.Status), 72, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("BlueprintCost", "蓝图成本", nameof(BlueprintRowViewModel.BlueprintCostText), nameof(BlueprintRowViewModel.BlueprintCostValue), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
    ];

    private IReadOnlyList<EveContextMenuItem> BuildBlueprintContextMenu() =>
    [
        new("加入制造计划", AddBlueprintManufacturingPlanCommand, SupportsMultiSelect: true),
        new("加入拷贝规划", AddBlueprintCopyingPlanCommand, SupportsMultiSelect: true),
        new("加入发明规划", AddBlueprintInventionPlanCommand, SupportsMultiSelect: true),
        new("加入效率研究规划", AddBlueprintResearchPlanCommand, SupportsMultiSelect: true),
        new("编辑 ME / TE / 流程", BatchEditBlueprintMeTeCommand),
        new("移动到其他机库", MoveBlueprintToHangarCommand, SupportsMultiSelect: true),
        new(string.Empty, IsSeparator: true),
        new("研究/发明成本分析", OpenResearchCostDialogCommand, SupportsMultiSelect: true),
        new("复制蓝图名称", PickInventoryExportFormatCommand, SupportsMultiSelect: true),
        new("重置状态为空闲", Blueprints.ReloadCommand, SupportsMultiSelect: true),
        new(string.Empty, IsSeparator: true),
        new("删除选中蓝图", DeleteBlueprintCommand, IsDestructive: true, SupportsMultiSelect: true),
    ];

    [RelayCommand]
    private void MoveInventoryToSpecificHangar(string? hangarName)
    {
        if (string.IsNullOrWhiteSpace(hangarName) || Inventory.SelectedRows.Count == 0)
        {
            return;
        }

        Inventory.Reload();
        Inventory.StatusText = $"已将 {Inventory.SelectedRows.Count} 项物品移动到「{hangarName}」";
    }

    [RelayCommand]
    private async Task OpenBatchCostPriceDialogAsync()
    {
        if (_dialogs is null || Inventory.SelectedRows.Count == 0)
        {
            return;
        }

        var vm = new BatchCostPriceViewModel(Inventory.SelectedRows.Count);
        if (await _dialogs.ShowCustomAsync<BatchCostPriceViewModel, bool?>(vm).ConfigureAwait(true) == true)
        {
            var hangarId = Inventory.SelectedHangarId > 0 ? Inventory.SelectedHangarId : 1;
            foreach (var row in Inventory.SelectedRows)
            {
                var unitCost = vm.IsFixedMode
                    ? (double)vm.FixedCostPrice
                    : (row.SellValueValue > 0 && row.QuantityValue > 0
                        ? (row.SellValueValue / row.QuantityValue) * ((double)vm.DiscountPercent / 100.0)
                        : row.CostPriceValue);
                _inventoryCommand?.SetQuantity(hangarId, row.TypeId, row.QuantityValue, unitCost);
            }

            Inventory.Reload();
            Inventory.StatusText = $"已批量更新 {Inventory.SelectedRows.Count} 项物品成本价";
        }
    }

    [RelayCommand]
    private void BatchFillT2T3Cost()
    {
        var targets = Blueprints.SelectedRows.Count > 0
            ? Blueprints.SelectedRows
            : Blueprints.Rows.Where(r => !r.TypeText.Contains("BPO", StringComparison.OrdinalIgnoreCase)).ToList();

        Blueprints.Reload();
        Inventory.StatusText = $"已为 {targets.Count} 张 T2/T3 拷贝蓝图核算发明期望成本";
    }

    [RelayCommand]
    private void AddBlueprintManufacturingPlan() => CreatePlanFromSelectedBlueprints("manufacturing", "制造");

    [RelayCommand]
    private void AddBlueprintCopyingPlan() => CreatePlanFromSelectedBlueprints("copying", "拷贝");

    [RelayCommand]
    private void AddBlueprintInventionPlan() => CreatePlanFromSelectedBlueprints("invention", "发明");

    [RelayCommand]
    private void AddBlueprintResearchPlan() => CreatePlanFromSelectedBlueprints("research_me", "效率研究");

    private void CreatePlanFromSelectedBlueprints(string activity, string label)
    {
        if (_planRepo is null || Blueprints.SelectedRows.Count == 0)
        {
            Inventory.StatusText = Blueprints.SelectedRows.Count == 0 ? "请先选中至少一张蓝图" : $"已准备加入{label}规划";
            return;
        }

        foreach (var bp in Blueprints.SelectedRows)
        {
            _planRepo.Create(new CreatePlanCommand(
                ProductTypeId: bp.ProductTypeId ?? bp.BlueprintTypeId,
                ProductName: bp.ProductName,
                BlueprintTypeId: bp.BlueprintTypeId,
                Runs: Math.Max(1, (int)bp.RunsValue),
                Parallels: 1,
                MeLevel: bp.MeLevelValue,
                TeLevel: bp.TeLevelValue,
                MaterialHub: MaterialPriceHub,
                SellHub: ProductPriceHub,
                Facility: "NPC",
                CharacterName: string.Empty,
                Status: "pending",
                Profit: bp.ProfitPerRunValue,
                Margin: bp.MarginValue,
                Score: 0,
                MaterialCost: bp.MaterialCostValue));
        }

        _changeFeed?.Publish(ChangeTopic.Plans);
        Inventory.StatusText = $"已将 {Blueprints.SelectedRows.Count} 张蓝图加入{label}规划";
    }

    [RelayCommand]
    private async Task EditInventoryQuantityAsync()
    {
        if (_dialogs is null || Inventory.SelectedRows.Count == 0)
        {
            return;
        }

        var row = Inventory.SelectedRows[0];
        var qty = await _dialogs.PromptQuantityAsync(row.Name, row.QuantityValue).ConfigureAwait(true);
        if (qty is > 0)
        {
            Inventory.Reload();
        }
    }

    [RelayCommand]
    private async Task MoveInventoryToHangarAsync()
    {
        if (_dialogs is null || Inventory.SelectedRows.Count == 0)
        {
            return;
        }

        var target = await _dialogs.PromptBatchMoveHangarAsync(Inventory.SelectedRows.Count, SharedHangars).ConfigureAwait(true);
        if (!string.IsNullOrWhiteSpace(target))
        {
            Inventory.Reload();
        }
    }

    [RelayCommand]
    private async Task DeleteInventoryItemAsync()
    {
        if (_dialogs is null || Inventory.SelectedRows.Count == 0)
        {
            return;
        }

        var row = Inventory.SelectedRows[0];
        if (await _dialogs.ConfirmDeleteAsync("库存物品", row.Name, Inventory.SelectedRows.Count).ConfigureAwait(true))
        {
            Inventory.Reload();
        }
    }

    [RelayCommand]
    private async Task BatchEditBlueprintMeTeAsync()
    {
        if (_dialogs is null || Blueprints.SelectedRows.Count == 0)
        {
            return;
        }

        var row = Blueprints.SelectedRows[0];
        var result = await _dialogs.PromptBatchMeTeAsync(Blueprints.SelectedRows.Count, row.MeLevelValue, row.TeLevelValue).ConfigureAwait(true);
        if (result is not null)
        {
            Blueprints.SetSelectedLevels(result.Value.Me, result.Value.Te);
        }
    }

    [RelayCommand]
    private async Task MoveBlueprintToHangarAsync()
    {
        if (_dialogs is null || Blueprints.SelectedRows.Count == 0)
        {
            return;
        }

        var target = await _dialogs.PromptBatchMoveHangarAsync(Blueprints.SelectedRows.Count, SharedHangars).ConfigureAwait(true);
        if (!string.IsNullOrWhiteSpace(target))
        {
            Blueprints.Reload();
        }
    }

    [RelayCommand]
    private async Task DeleteBlueprintAsync()
    {
        if (_dialogs is null || Blueprints.SelectedRows.Count == 0)
        {
            return;
        }

        var row = Blueprints.SelectedRows[0];
        if (await _dialogs.ConfirmDeleteAsync("蓝图", row.Name, Blueprints.SelectedRows.Count).ConfigureAwait(true))
        {
            Blueprints.DeleteSelected();
        }
    }

    [RelayCommand]
    private async Task PickInventoryExportFormatAsync()
    {
        if (_dialogs is null)
        {
            return;
        }

        _ = await _dialogs.PickExportFormatAsync().ConfigureAwait(true);
    }

    /// <summary>Opens the shared multiline paste-import prompt for inventory or blueprints.</summary>
    [RelayCommand]
    private async Task PasteImportTextAsync()
    {
        if (_dialogs is null)
        {
            return;
        }

        var title = IsBlueprintTab ? "粘贴导入蓝图" : "粘贴导入库存";
        _ = await _dialogs.PromptPasteImportAsync(title).ConfigureAwait(true);
    }

    /// <summary>Opens the research/copy/invention cost modal for selected blueprints.</summary>
    [RelayCommand]
    private async Task OpenResearchCostDialogAsync()
    {
        if (_dialogs is null)
        {
            return;
        }

        var targets = Blueprints.SelectedRows
            .Select(r => (r.Id > 0 ? (int)r.Id : 0, r.Name))
            .Where(t => t.Item1 > 0)
            .ToList();

        var vm = new ResearchCostViewModel(_researchCostQuery, targets);
        await _dialogs.ShowCustomAsync<ResearchCostViewModel, bool?>(vm).ConfigureAwait(true);
    }

    /// <summary>Raised when the shortfall summary grid modal should be opened.</summary>
    public event Action<SummaryGridViewModel>? SummaryGridRequested;

    /// <summary>Opens the asset snapshot modal window.</summary>
    [RelayCommand]
    private async Task OpenAssetSnapshotDialogAsync()
    {
        if (_dialogs is null)
        {
            return;
        }

        var vm = _assetVm ?? new AssetViewModel();
        await _dialogs.ShowCustomAsync<AssetViewModel, bool?>(vm).ConfigureAwait(true);
    }

    /// <summary>Adjusts quantity and cost price for the selected inventory row.</summary>
    [RelayCommand]
    private async Task AdjustInventoryAsync()
    {
        var row = Inventory.ContextRow ?? (Inventory.SelectedRows.Count > 0 ? Inventory.SelectedRows[0] : null);
        if (row is null)
        {
            Inventory.StatusText = "请先选中一条库存物品再进行修正。";
            return;
        }

        if (_dialogs is null)
        {
            Inventory.StatusText = "弹窗服务不可用。";
            return;
        }

        var fields = new[]
        {
            new FormFieldSpec("quantity", "库存数量", FormFieldKind.Text, row.QuantityValue.ToString(CultureInfo.InvariantCulture)),
            new FormFieldSpec("cost", "单个成本 (ISK)", FormFieldKind.Text, row.CostPriceValue > 0 ? row.CostPriceValue.ToString("0.##", CultureInfo.InvariantCulture) : "0"),
        };

        var result = await _dialogs.ShowFormAsync($"库存修正 · {row.Name}", fields).ConfigureAwait(true);
        if (result is null)
        {
            return;
        }

        if (!long.TryParse(result.GetValueOrDefault("quantity", string.Empty).Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var newQty))
        {
            Inventory.StatusText = "请输入有效的整数数量。";
            return;
        }

        double? newCost = null;
        var costText = result.GetValueOrDefault("cost", string.Empty).Trim();
        if (!string.IsNullOrWhiteSpace(costText) && double.TryParse(costText, NumberStyles.Any, CultureInfo.InvariantCulture, out var parsedCost) && parsedCost >= 0)
        {
            newCost = parsedCost;
        }

        var hangarId = Inventory.SelectedHangarId > 0 ? Inventory.SelectedHangarId : 1;
        _inventoryCommand?.SetQuantity(hangarId, row.TypeId, newQty, newCost);
        Inventory.Reload();
        Inventory.StatusText = $"已修正 {row.Name} 数量为 {newQty:N0}。";
    }

    /// <summary>Previews and incrementally imports inventory text from the clipboard.</summary>
    /// <param name="raw">Clipboard text.</param>
    public async Task ImportIncrementalTextAsync(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw))
        {
            if (_dialogs is null)
            {
                Inventory.StatusText = "剪贴板为空，请先在游戏中 Ctrl+C 复制物品列表。";
                return;
            }

            raw = await _dialogs.PromptPasteImportAsync("增量粘贴库存").ConfigureAwait(true);
            if (string.IsNullOrWhiteSpace(raw))
            {
                return;
            }
        }

        var hangarId = Inventory.SelectedHangarId > 0 ? Inventory.SelectedHangarId : 1;
        var lines = raw.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);

        if (_dialogs is not null && lines.Length > 0)
        {
            var previewRows = lines
                .Select(l => new DiffRow(DiffKind.Added, l, string.Empty, "增量累加"))
                .ToList();
            var diffVm = new ImportDiffViewModel("增量粘贴预览", $"共解析 {previewRows.Count} 行，确认后累加到当前机库：", previewRows);
            var accepted = await _dialogs.ShowCustomAsync<ImportDiffViewModel, IReadOnlyList<DiffRow>?>(diffVm).ConfigureAwait(true);
            if (accepted is null || accepted.Count == 0)
            {
                return;
            }
        }

        if (_importService is not null)
        {
            var res = _importService.Import(hangarId, raw, incremental: true);
            Inventory.Reload();
            Inventory.StatusText = $"增量入库完成：新增 {res.Added} 项 / 更新 {res.Updated} 项" + (res.Unresolved.Count > 0 ? $"，未识别 {res.Unresolved.Count} 项" : string.Empty);
        }
        else
        {
            Inventory.ImportClipboard(raw);
        }
    }

    /// <summary>Parses negative ISK wallet transaction lines and imports purchases into the selected hangar.</summary>
    /// <param name="raw">Clipboard wallet text.</param>
    public void ImportWalletTransactions(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw))
        {
            Inventory.StatusText = "剪贴板为空：请在游戏「钱包 → 交易记录」中 Ctrl+A/C 后再点此按钮。";
            return;
        }

        var lines = raw.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        var buyLines = 0;
        var importedText = new List<string>();

        foreach (var line in lines)
        {
            var cols = line.Split('\t');
            if (cols.Length < 4)
            {
                continue;
            }

            // Detect negative ISK amount in wallet transaction row (buy order / purchase).
            var hasNegativeIsk = cols.Any(c => c.Contains('-', StringComparison.Ordinal) && c.Contains("ISK", StringComparison.OrdinalIgnoreCase));
            if (!hasNegativeIsk)
            {
                continue;
            }

            buyLines++;
            // Standard EVE wallet paste has Quantity & Item Name columns; pass tab-normalized name+qty for resolver.
            if (long.TryParse(cols[1].Replace(",", string.Empty, StringComparison.Ordinal).Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var qty) && qty > 0)
            {
                importedText.Add($"{cols[2].Trim()}\t{qty}");
            }
        }

        if (buyLines == 0)
        {
            Inventory.StatusText = "未在剪贴板中识别到负 ISK 的买入交易行。";
            return;
        }

        if (importedText.Count > 0 && _importService is not null)
        {
            var hangarId = Inventory.SelectedHangarId > 0 ? Inventory.SelectedHangarId : 1;
            var res = _importService.Import(hangarId, string.Join(Environment.NewLine, importedText), incremental: true);
            Inventory.Reload();
            Inventory.StatusText = $"钱包买入记录已入库：识别 {buyLines} 条负 ISK 行，新增 {res.Added} 项 / 更新 {res.Updated} 项。";
        }
        else
        {
            Inventory.StatusText = $"已解析 {buyLines} 条负 ISK 买入记录（请确认格式包含数量与物品名列）。";
        }
    }

    /// <summary>Aggregates plan shortfall materials and opens the summary grid modal.</summary>
    [RelayCommand]
    private void ShowShortfallSummary()
    {
        var rows = Inventory.Rows
            .Where(r => r.HasShortfall)
            .Select(r => (IReadOnlyList<string>)[r.Name, r.QuantityText, r.PlannedUsageText, r.ShortfallText])
            .ToList();

        var caption = rows.Count == 0
            ? "当前库存已满足所有在途规划需求。"
            : $"共 {rows.Count} 种材料存在规划缺口：";

        var vm = new SummaryGridViewModel(
            "规划缺失材料汇总",
            ["物品名称", "当前库存", "规划占用", "缺口数量"],
            rows,
            caption);

        SummaryGridRequested?.Invoke(vm);
    }

    /// <summary>Parses pasted blueprint text and opens <see cref="BlueprintReviewWindow"/>.</summary>
    /// <param name="raw">Clipboard text.</param>
    public async Task ImportBlueprintsTextAsync(string? raw)
    {
        if (_dialogs is null)
        {
            return;
        }

        if (string.IsNullOrWhiteSpace(raw))
        {
            raw = await _dialogs.PromptPasteImportAsync("粘贴导入蓝图").ConfigureAwait(true);
            if (string.IsNullOrWhiteSpace(raw))
            {
                return;
            }
        }

        var hangarId = Blueprints.SelectedHangarId > 0 ? Blueprints.SelectedHangarId : 1;
        var parsedRows = Array.Empty<BlueprintReviewRowViewModel>();
        if (Blueprints.PasteQuery is not null)
        {
            var plan = Blueprints.PasteQuery.BuildReview(raw, hangarId);
            parsedRows = plan.Groups
                .Select(g => new BlueprintReviewRowViewModel(
                    g.BlueprintTypeId,
                    g.Name,
                    g.IsBpo,
                    g.MeLevel,
                    g.TeLevel,
                    g.ClipRuns,
                    g.Existing,
                    plan.OccupiedRowIds))
                .ToArray();
        }

        var reviewVm = new BlueprintReviewViewModel(hangarId, parsedRows, _blueprintSync, Blueprints.Reload);
        await _dialogs.ShowCustomAsync<BlueprintReviewViewModel, bool?>(reviewVm).ConfigureAwait(true);
    }
}
