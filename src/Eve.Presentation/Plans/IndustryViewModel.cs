using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Pages;
using Eve.Presentation.Procurement;
using Eve.Presentation.Services;
using Eve.Presentation.Startable;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Plans;

/// <summary>The industry page: three views over the same plans.</summary>
/// <remarks>
/// <para>
/// v1 keeps these on one page behind a 数据视图 / 甘特图 / 可开工 switcher, and the
/// arrangement matters: the filter you set in the data view is still in force when you
/// switch to the gantt. v2 had split them into three navigation entries, which lost that
/// -- you would filter in one and land on an unrelated page.
/// </para>
/// <para>
/// This type owns the selection and the shared filter; the three view models still do their
/// own loading, so switching views does not rebuild the ones you left.
/// </para>
/// </remarks>
public sealed partial class IndustryViewModel : ViewModelBase, Eve.Presentation.Shell.IPageLifecycle
{
    public string? UpdateStatusBar() => "工业制造 · 生产计划与排程";

    public Task OnShownAsync(CancellationToken ct = default)
    {
        EnsureLoaded();
        return Task.CompletedTask;
    }

    /// <summary>App settings, used to persist the price-source bar.</summary>
    private readonly Eve.Application.Settings.IAppSettingsStore? _settings;
    private readonly Eve.Application.Settings.IHangarConfigService? _hangars;
    private readonly Eve.Application.Rigs.IRigBonusQuery? _rigs;
    private readonly Eve.Application.Capacity.ICharCapacityQuery? _capacity;
    private readonly Eve.Application.Queries.IPlanQuery? _planQuery;
    private readonly Eve.Application.Commands.IPlanExecutionCommand? _execution;
    private readonly Eve.Application.Commands.IPlanDecomposePreviewQuery? _decomposePreview;
    private readonly IDialogService? _dialogs;
    private readonly Eve.Application.Queries.IItemQuery? _itemQuery;
    private readonly Eve.Application.Queries.IScoringQuery? _scoringQuery;
    private readonly IChangeFeed? _changeFeed;
    private bool _suppressBlueprintSuggest;

    /// <summary>Hub names in the same order as <see cref="HubIds"/>.</summary>
    public IReadOnlyList<string> HubNames { get; } =
        [.. Eve.Domain.Market.TradeHubs.All.Select(hub => hub.FullName)];

    /// <summary>Hub region ids, positionally matched to <see cref="HubNames"/>.</summary>
    /// <remarks>
    /// Kept as values rather than parsed back out of the labels: the label is display text
    /// and may be retranslated, while the region id has to stay exact.
    /// </remarks>
    private static readonly int[] HubIds = [.. Eve.Domain.Market.TradeHubs.All.Select(hub => hub.RegionId)];

    /// <summary>Price type choices.</summary>
    public IReadOnlyList<string> PriceTypeNames { get; } = ["卖单", "买单"];

    /// <summary>Price type values, positionally matched to <see cref="PriceTypeNames"/>.</summary>
    private static readonly string[] PriceTypeValues = ["sell", "buy"];

    /// <summary>Material hub index.</summary>
    [ObservableProperty]
    public partial int MaterialHubIndex { get; set; }

    /// <summary>Product hub index.</summary>
    [ObservableProperty]
    public partial int ProductHubIndex { get; set; }

    /// <summary>Material price type index.</summary>
    [ObservableProperty]
    public partial int MaterialPriceTypeIndex { get; set; }

    /// <summary>Product price type index.</summary>
    [ObservableProperty]
    public partial int ProductPriceTypeIndex { get; set; }

    /// <summary>Material price multiplier.</summary>
    [ObservableProperty]
    public partial decimal MaterialMultiplier { get; set; } = 1.0m;

    /// <summary>Product price multiplier.</summary>
    [ObservableProperty]
    public partial decimal ProductMultiplier { get; set; } = 1.0m;

    /// <summary>Status text for the price bar.</summary>
    [ObservableProperty]
    public partial string PriceStatus { get; set; } = string.Empty;

    /// <summary>Load the saved price source into the bar.</summary>
    private void LoadPriceSettings()
    {
        var current = _settings?.Load().EffectivePriceSettings
            ?? Eve.Application.Queries.PriceSettings.Default;

        MaterialHubIndex = Math.Max(0, Array.IndexOf(HubIds, current.MaterialHub));
        ProductHubIndex = Math.Max(0, Array.IndexOf(HubIds, current.ProductHub));
        MaterialPriceTypeIndex = Math.Max(0, Array.IndexOf(PriceTypeValues, current.MaterialPriceType));
        ProductPriceTypeIndex = Math.Max(0, Array.IndexOf(PriceTypeValues, current.ProductPriceType));
        MaterialMultiplier = (decimal)current.MaterialMultiplier;
        ProductMultiplier = (decimal)current.ProductMultiplier;
    }

    /// <summary>Persist the price source and reload the data view.</summary>
    /// <remarks>
    /// Saving then reloading is the point: a price source the user cannot see the effect of
    /// is a setting that looks saved and changes nothing. The plans' cost and profit columns
    /// are recomputed from the new hubs on the spot.
    /// </remarks>
    [CommunityToolkit.Mvvm.Input.RelayCommand]
    public void SavePriceSettings()
    {
        if (_settings is null)
        {
            PriceStatus = "设置不可用：数据库未就绪。";
            return;
        }

        try
        {
            var current = _settings.Load();
            var updated = new Eve.Application.Queries.PriceSettings(
                MaterialHub: HubIds[Math.Clamp(MaterialHubIndex, 0, HubIds.Length - 1)],
                ProductHub: HubIds[Math.Clamp(ProductHubIndex, 0, HubIds.Length - 1)],
                MaterialPriceType: PriceTypeValues[Math.Clamp(MaterialPriceTypeIndex, 0, PriceTypeValues.Length - 1)],
                ProductPriceType: PriceTypeValues[Math.Clamp(ProductPriceTypeIndex, 0, PriceTypeValues.Length - 1)],
                MaterialMultiplier: (double)MaterialMultiplier,
                ProductMultiplier: (double)ProductMultiplier);

            _settings.Save(current with { PriceSettings = updated });
            PlanTable.Reload();
            PriceStatus = "价格来源已保存，计划已按新价格重算。";
        }
        catch (InvalidOperationException)
        {
            PriceStatus = "保存失败（数据库或设置文件不可写）。";
        }
        catch (IOException)
        {
            PriceStatus = "保存失败（设置文件不可写）。";
        }
    }
    /// <summary>Build the hangar-settings dialog model.</summary>
    /// <returns>A model wired to the same services this page uses.</returns>
    /// <remarks>
    /// The dialog is built here rather than in the view so the view never touches services:
    /// keeping service lookups out of the view is what lets the dialogs be constructed in a
    /// test without a running application.
    /// </remarks>
    public Eve.Presentation.Dialogs.HangarSettingsViewModel CreateHangarSettings() =>
        new(_hangars, _rigs, _settings);

    /// <summary>Build the line launcher.</summary>
    /// <returns>A model that recommends pending plans against free lines.</returns>
    /// <remarks>
    /// The start delegate reports the failure text rather than a bool: "materials short" and
    /// "line full" need different fixes, and the launcher shows the reason.
    /// </remarks>
    public Eve.Presentation.Dialogs.LauncherViewModel CreateLauncher() =>
        new(_capacity, _planQuery, StartPlan, _execution);

    /// <summary>Opens the modal procurement helper window.</summary>
    [RelayCommand]
    private async Task OpenProcurementDialogAsync()
    {
        if (_dialogs is not null)
        {
            await _dialogs.ShowCustomAsync<ProcurementViewModel, bool?>(Procurement).ConfigureAwait(true);
            return;
        }

        SelectedView = 3;
    }

    /// <summary>Opens the modal startable blueprint window.</summary>
    [RelayCommand]
    private async Task OpenStartableDialogAsync()
    {
        if (_dialogs is not null)
        {
            await _dialogs.ShowCustomAsync<StartableViewModel, bool?>(Startable).ConfigureAwait(true);
            return;
        }

        SelectedView = 2;
    }

    /// <summary>Opens the BOM breakdown modal window for the selected plan.</summary>
    [RelayCommand]
    private async Task OpenBomBreakdownDialogAsync()
    {
        if (_dialogs is null)
        {
            return;
        }

        var vm = new BomBreakdownViewModel(PlanTable.ContextRow, _decomposePreview);
        await _dialogs.ShowCustomAsync<BomBreakdownViewModel, bool?>(vm).ConfigureAwait(true);
    }

    private string? StartPlan(long planId)
    {
        if (_execution is null)
        {
            return "启动功能不可用";
        }

        var result = _execution.Start(planId);
        if (result.Ok)
        {
            return null;
        }

        return string.IsNullOrWhiteSpace(result.Message) ? "启动失败" : result.Message;
    }

    /// <summary>The view currently shown.</summary>
    /// <remarks>0 = data, 1 = gantt, 2 = startable, matching v1's switcher order.</remarks>
    [ObservableProperty]
    public partial int SelectedView { get; set; }

    /// <summary>Names of the three views, in switcher order.</summary>
    public IReadOnlyList<string> ViewNames { get; } = ["数据视图", "甘特图", "可开工", "采购助手"];


    /// <summary>Status filter choices, matching v1's five labels.</summary>
    public IReadOnlyList<string> StatusFilters { get; } = ["全部", "待排", "运行中", "待下线", "已完成"];

    /// <summary>Capacity-line filter choices, matching v1's three lines.</summary>
    public IReadOnlyList<string> LineFilters { get; } = ["全部", "制造", "科研", "反应"];

    /// <summary>Selected status filter index.</summary>
    [ObservableProperty]
    public partial int StatusFilterIndex { get; set; }

    /// <summary>Selected capacity-line filter index.</summary>
    [ObservableProperty]
    public partial int LineFilterIndex { get; set; }

    /// <summary>Line labels paired with the values the domain uses.</summary>
    /// <remarks>
    /// Kept next to the labels rather than derived from them: a label is display text and
    /// may be translated, while the value has to stay stable because the domain matches on
    /// it. Deriving one from the other would break the filter the first time a label changed.
    /// </remarks>
    private static readonly string[] LineValues =
        [string.Empty, "manufacturing", "research", "reaction"];
    /// <summary>The plan table (数据视图).</summary>
    public PlanTableViewModel PlanTable { get; }

    /// <summary>The gantt chart (甘特图).</summary>
    public GanttViewModel Gantt { get; }

    /// <summary>The startable-blueprints reverse lookup (可开工).</summary>
    public StartableViewModel Startable { get; }

    /// <summary>Materials to buy for in-progress plans (采购助手).</summary>
    /// <remarks>
    /// v1 reaches this from a button on the industry page rather than from its own nav
    /// entry: the list only means anything as a consequence of the plans above it.
    /// </remarks>
    public ProcurementViewModel Procurement { get; }

    /// <summary>Create the page.</summary>
    /// <param name="planTable">Data view.</param>
    /// <param name="gantt">Gantt view.</param>
    /// <param name="startable">Startable view.</param>
    public IndustryViewModel(
        PlanTableViewModel planTable,
        GanttViewModel gantt,
        StartableViewModel startable,
        ProcurementViewModel procurement,
        Eve.Application.Settings.IAppSettingsStore? settings = null,
        Eve.Application.Settings.IHangarConfigService? hangars = null,
        Eve.Application.Rigs.IRigBonusQuery? rigs = null,
        Eve.Application.Capacity.ICharCapacityQuery? capacity = null,
        Eve.Application.Queries.IPlanQuery? planQuery = null,
        Eve.Application.Commands.IPlanExecutionCommand? execution = null,
        Eve.Application.Commands.IPlanDecomposePreviewQuery? decomposePreview = null,
        IDialogService? dialogs = null,
        Eve.Application.Queries.IItemQuery? itemQuery = null,
        Eve.Application.Queries.IScoringQuery? scoringQuery = null,
        IChangeFeed? changeFeed = null)
    {
        ArgumentNullException.ThrowIfNull(planTable);
        ArgumentNullException.ThrowIfNull(gantt);
        ArgumentNullException.ThrowIfNull(startable);

        PlanTable = planTable;
        Gantt = gantt;
        Startable = startable;
        Procurement = procurement;
        _settings = settings;
        _hangars = hangars;
        _rigs = rigs;
        _capacity = capacity;
        _planQuery = planQuery;
        _execution = execution;
        _decomposePreview = decomposePreview;
        _dialogs = dialogs;
        _itemQuery = itemQuery;
        _scoringQuery = scoringQuery;
        _changeFeed = changeFeed;

        LoadPriceSettings();
    }

    /// <summary>The view model currently shown.</summary>
    /// <remarks>
    /// Read by the content host. Kept as a computed property so it can never fall out of
    /// step with <see cref="SelectedView"/>.
    /// </remarks>
    public ViewModelBase CurrentView => SelectedView switch
    {
        1 => Gantt,
        2 => Startable,
        3 => Procurement,
        _ => PlanTable,
    };

    /// <summary>Load on first display, and again when the view changes.</summary>
    /// <remarks>
    /// Each child loads itself, once. Switching back and forth therefore costs nothing
    /// after the first visit, which matters because the plan query is the slowest one here.
    /// </remarks>
    public void EnsureLoaded()
    {
        // Push before loading. A filter index assigned in a field initializer writes the
        // backing field directly, so OnStatusFilterIndexChanged never runs and the child
        // would load unfiltered while the combo box already showed a value.
        PushFilters();

        switch (SelectedView)
        {
            case 1:
                Gantt.EnsureLoaded();
                break;
            case 2:
                Startable.EnsureLoaded();
                break;
            case 3:
                Procurement.EnsureLoaded();
                break;
            default:
                PlanTable.EnsureLoaded();
                break;
        }
    }

    /// <summary>Whether the data table view is active.</summary>
    public bool IsDataView => SelectedView == 0;

    /// <summary>Whether the gantt chart view is active.</summary>
    public bool IsGanttView => SelectedView == 1;

    /// <summary>Whether the startable view is active.</summary>
    public bool IsStartableView => SelectedView == 2;

    /// <summary>Whether the procurement view is active.</summary>
    public bool IsProcurementView => SelectedView == 3;

    /// <summary>Blueprint input box text.</summary>
    [CommunityToolkit.Mvvm.ComponentModel.ObservableProperty]
    public partial string BlueprintInputText { get; set; } = string.Empty;

    /// <summary>Autocomplete suggestions under BlueprintInputText.</summary>
    public ObservableCollection<QuerySuggestItem> BlueprintSuggestions { get; } = [];

    [ObservableProperty]
    public partial bool IsBlueprintSuggestOpen { get; set; }

    public string TotalMaterialCostText
    {
        get
        {
            var total = PlanTable.Rows.Sum(r => r.CostValue);
            return total > 0 ? total.ToString("N0", CultureInfo.InvariantCulture) + " ISK" : "0 ISK";
        }
    }

    public string TotalVolumeText
    {
        get
        {
            var vol = Procurement.ToBuy.Sum(r => r.TotalVolume);
            return vol.ToString("N2", CultureInfo.InvariantCulture) + " m³";
        }
    }

    partial void OnBlueprintInputTextChanged(string value)
    {
        if (_suppressBlueprintSuggest)
        {
            return;
        }

        BlueprintSuggestions.Clear();
        var kw = value?.Trim() ?? string.Empty;
        if (_itemQuery is null || kw.Length == 0)
        {
            IsBlueprintSuggestOpen = false;
            return;
        }

        try
        {
            foreach (var item in _itemQuery.SearchByName(kw, 12))
            {
                var name = item.ZhName ?? item.EnName;
                if (!string.IsNullOrWhiteSpace(name))
                {
                    BlueprintSuggestions.Add(new QuerySuggestItem(item.TypeId, name, $"#{item.TypeId}"));
                }
            }

            IsBlueprintSuggestOpen = BlueprintSuggestions.Count > 0;
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            BlueprintSuggestions.Clear();
            IsBlueprintSuggestOpen = false;
            PlanTable.MenuStatus = $"本地物品库未就绪或查询失败：{ex.Message}";
        }
    }

    [RelayCommand]
    private void SelectBlueprintSuggestion(QuerySuggestItem? item)
    {
        if (item is null)
        {
            return;
        }

        IsBlueprintSuggestOpen = false;
        _suppressBlueprintSuggest = true;
        try
        {
            BlueprintInputText = item.Name;
        }
        finally
        {
            _suppressBlueprintSuggest = false;
        }

        AddBlueprint();
    }

    public void SelectFirstBlueprintSuggestion()
    {
        if (BlueprintSuggestions.Count > 0)
        {
            SelectBlueprintSuggestion(BlueprintSuggestions[0]);
        }
        else
        {
            AddBlueprint();
        }
    }

    [RelayCommand]
    private void SelectDataView() => SelectedView = 0;

    [RelayCommand]
    private void SelectGanttView() => SelectedView = 1;

    [RelayCommand]
    private void FillFromInventory()
    {
        Procurement.EnsureLoaded();
        PlanTable.Reload();
        PriceStatus = "已按当前机库库存重新核算备料占用与缺口";
        OnPropertyChanged(nameof(TotalMaterialCostText));
        OnPropertyChanged(nameof(TotalVolumeText));
    }

    /// <summary>Whether any ready plans exist for one-click delivery.</summary>
    public bool CompleteAllVisible => PlanTable.Rows.Any(r => r.StatusValue == "ready");

    /// <summary>Dynamic text for the complete-all button.</summary>
    public string CompleteAllText
    {
        get
        {
            var count = PlanTable.Rows.Count(r => r.StatusValue == "ready");
            return count > 0 ? $"全部下线 ({count})" : "全部下线";
        }
    }

    /// <summary>Selects a plan row by ID (used when clicking a bar in the Gantt chart).</summary>
    /// <param name="planId">Plan ID.</param>
    public void SelectPlanById(long planId)
    {
        var match = PlanTable.Rows.FirstOrDefault(r => r.Id == planId);
        if (match is not null)
        {
            PlanTable.ContextRow = match;
        }
    }

    /// <summary>Raised when the user clicks "产线启动小助手".</summary>
    public event Action<LauncherViewModel>? OpenLauncherRequested;

    /// <summary>Raised when the user clicks "从全物品添加".</summary>
    public event Action<CreatePlanViewModel>? OpenCreatePlanRequested;

    /// <summary>Raised when the user opens a summary table dialog.</summary>
    public event Action<SummaryGridViewModel>? OpenSummaryGridRequested;

    /// <summary>Columns for the embedded Startable EveDataGrid.</summary>
    public IReadOnlyList<EveGridColumnSpec> StartableColumns { get; } =
    [
        new("Product", "产物", nameof(StartableRowViewModel.ProductName), nameof(StartableRowViewModel.ProductName), 160, EveColumnWidthMode.Star),
        new("Runs", "可做轮次", nameof(StartableRowViewModel.Runs), nameof(StartableRowViewModel.Runs), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("MissingKinds", "缺料种数", nameof(StartableRowViewModel.MissingKinds), nameof(StartableRowViewModel.MissingKinds), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("MissingDetail", "缺料明细", nameof(StartableRowViewModel.MissingDetailText), nameof(StartableRowViewModel.MissingDetailText), 200, EveColumnWidthMode.Star),
        new("MaterialCost", "材料成本", nameof(StartableRowViewModel.MaterialCostText), nameof(StartableRowViewModel.MaterialCostText), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
        new("OutputValue", "产出估值", nameof(StartableRowViewModel.OutputValueText), nameof(StartableRowViewModel.OutputValueText), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen"),
        new("Profit", "预估利润", nameof(StartableRowViewModel.ProfitText), nameof(StartableRowViewModel.ProfitText), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen"),
    ];

    /// <summary>Columns for the embedded Procurement EveDataGrid.</summary>
    public IReadOnlyList<EveGridColumnSpec> ProcurementColumns { get; } =
    [
        new("Name", "材料名称", nameof(ProcurementRowViewModel.Name), nameof(ProcurementRowViewModel.Name), 180, EveColumnWidthMode.Star),
        new("Need", "总需求", nameof(ProcurementRowViewModel.Need), nameof(ProcurementRowViewModel.Need), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Owned", "库存已有", nameof(ProcurementRowViewModel.Owned), nameof(ProcurementRowViewModel.Owned), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("ToBuy", "需采购", nameof(ProcurementRowViewModel.ToBuy), nameof(ProcurementRowViewModel.ToBuy), 90, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentOrange", IsNumeric: true),
        new("Price", "参考单价", nameof(ProcurementRowViewModel.PriceText), nameof(ProcurementRowViewModel.PriceText), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
        new("Total", "采购总额", nameof(ProcurementRowViewModel.TotalText), nameof(ProcurementRowViewModel.TotalText), 115, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen"),
        new("Volume", "总体积 m³", nameof(ProcurementRowViewModel.VolumeText), nameof(ProcurementRowViewModel.VolumeText), 95, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
    ];

    /// <summary>Opens the non-modal singleton manufacturable-items browser window.</summary>
    [RelayCommand]
    private void AddFromAll()
    {
        if (_dialogs is not null)
        {
            var vm = new ManufacturableItemsViewModel(
                _scoringQuery,
                onCreatePlan: row =>
                {
                    BlueprintInputText = row.Name;
                    AddBlueprint();
                });
            _dialogs.ShowToolWindow("mfg_browser", vm);
            return;
        }

        OpenCreatePlanRequested?.Invoke(PlanTable.BuildCreatePlanModel());
    }

    /// <summary>Creates a plan from <see cref="BlueprintInputText"/>.</summary>
    [RelayCommand]
    private void AddBlueprint()
    {
        IsBlueprintSuggestOpen = false;
        if (PlanTable.CreateQuickPlan(BlueprintInputText))
        {
            _suppressBlueprintSuggest = true;
            try
            {
                BlueprintInputText = string.Empty;
            }
            finally
            {
                _suppressBlueprintSuggest = false;
            }

            _changeFeed?.Publish(ChangeTopic.Plans);
            OnPropertyChanged(nameof(CompleteAllVisible));
            OnPropertyChanged(nameof(CompleteAllText));
            OnPropertyChanged(nameof(TotalMaterialCostText));
            OnPropertyChanged(nameof(TotalVolumeText));
        }
    }

    /// <summary>Batch-delivers all ready plans (with hangar confirmation + invention outcome entry).</summary>
    [RelayCommand]
    private async Task CompleteAllAsync()
    {
        var ready = PlanTable.Rows.Where(r => r.StatusValue == "ready").ToList();
        if (ready.Count == 0)
        {
            return;
        }

        if (_dialogs is not null)
        {
            var completeVm = new CompletePlansViewModel(ready);
            if (await _dialogs.ShowCustomAsync<CompletePlansViewModel, bool?>(completeVm).ConfigureAwait(true) != true)
            {
                return;
            }

            if (completeVm.HasInventionPlans)
            {
                var invRows = completeVm.Plans
                    .Where(p => p.Include && p.IsInvention)
                    .Select(p => new InventionOutcomeRow(p.PlanId, p.ProductName, 1))
                    .ToList();
                var invVm = new InventionOutcomeListViewModel(invRows);
                await _dialogs.ShowCustomAsync<InventionOutcomeListViewModel, bool?>(invVm).ConfigureAwait(true);
            }
        }

        PlanTable.CompleteAllReady();
        _changeFeed?.Publish(ChangeTopic.Plans);
        _changeFeed?.Publish(ChangeTopic.Inventory);
        OnPropertyChanged(nameof(CompleteAllVisible));
        OnPropertyChanged(nameof(CompleteAllText));
        OnPropertyChanged(nameof(TotalMaterialCostText));
        OnPropertyChanged(nameof(TotalVolumeText));
    }

    /// <summary>Opens the line launcher dialog.</summary>
    [RelayCommand]
    private void OpenLauncher() => OpenLauncherRequested?.Invoke(CreateLauncher());

    /// <summary>Shows required blueprints summary table.</summary>
    [RelayCommand]
    private void ShowRequiredBlueprints()
    {
        var rows = PlanTable.Rows
            .Select(r => (IReadOnlyList<string>)[r.BlueprintText, r.ProductName, r.RunsText, r.Status])
            .ToList();
        OpenSummaryGridRequested?.Invoke(new SummaryGridViewModel(
            "所需蓝图表",
            ["蓝图", "产品", "流程", "状态"],
            rows,
            $"共 {rows.Count} 条在途计划"));
    }

    /// <summary>Shows required materials summary table.</summary>
    [RelayCommand]
    private void ShowRequiredMaterials()
    {
        Procurement.EnsureLoaded();
        var rows = Procurement.ToBuy
            .Select(r => (IReadOnlyList<string>)[r.Name, r.Need.ToString("N0"), r.Owned.ToString("N0"), r.ToBuy.ToString("N0"), r.TotalText])
            .ToList();
        OpenSummaryGridRequested?.Invoke(new SummaryGridViewModel(
            "填料总表",
            ["材料", "总需求", "库存已有", "需采购", "采购总额"],
            rows,
            $"共 {rows.Count} 种材料"));
    }

    /// <summary>Shows product outputs summary table.</summary>
    [RelayCommand]
    private void ShowProductOutputs()
    {
        var rows = PlanTable.Rows
            .Select(r => (IReadOnlyList<string>)[r.ProductName, r.RunsText, r.OutputText, r.CostText, r.ProfitText])
            .ToList();
        OpenSummaryGridRequested?.Invoke(new SummaryGridViewModel(
            "产出总表",
            ["产品", "流程", "输出", "成本", "利润"],
            rows,
            $"共 {rows.Count} 条计划"));
    }

    /// <summary>Shows character slot occupancy summary table.</summary>
    [RelayCommand]
    private void ShowCharacterOccupancy()
    {
        var caps = _capacity?.ListAll() ?? [];
        var rows = caps
            .Select(c =>
            {
                string LineText(string key) => c.Lines.FirstOrDefault(l => l.Line == key) is { } l ? $"{l.Used}/{l.Max}" : "—";
                return (IReadOnlyList<string>)[
                    c.CharacterName,
                    LineText("manufacturing"),
                    LineText("research"),
                    LineText("reaction")];
            })
            .ToList();
        OpenSummaryGridRequested?.Invoke(new SummaryGridViewModel(
            "人物占用",
            ["角色", "制造", "科研", "反应"],
            rows,
            $"共 {rows.Count} 名角色"));
    }

    /// <summary>Refreshes the active view and notifies ready-plan indicators.</summary>
    [CommunityToolkit.Mvvm.Input.RelayCommand]
    public void RefreshActiveView()
    {
        PlanTable.Reload();
        OnPropertyChanged(nameof(CompleteAllVisible));
        OnPropertyChanged(nameof(CompleteAllText));
        OnPropertyChanged(nameof(TotalMaterialCostText));
        OnPropertyChanged(nameof(TotalVolumeText));
    }

    partial void OnSelectedViewChanged(int value)
    {
        // Re-raise so the content host swaps; the child's own load is idempotent.
        OnPropertyChanged(nameof(CurrentView));
        OnPropertyChanged(nameof(IsDataView));
        OnPropertyChanged(nameof(IsGanttView));
        OnPropertyChanged(nameof(IsStartableView));
        OnPropertyChanged(nameof(IsProcurementView));
        EnsureLoaded();
    }

    /// <summary>Push the current filters down to the views that honour them.</summary>
    /// <remarks>
    /// Only the plan-backed views filter: the startable view lists blueprints derivable from
    /// inventory, which has nothing to do with a plan's status. v1 behaves the same way.
    /// </remarks>
    private void PushFilters()
    {
        var status = StatusFilterIndex >= 0 && StatusFilterIndex < StatusFilters.Count
            ? StatusFilters[StatusFilterIndex]
            : "全部";
        var line = LineFilterIndex >= 0 && LineFilterIndex < LineValues.Length
            ? LineValues[LineFilterIndex]
            : string.Empty;

        PlanTable.SetFilter(status, line);
    }

    partial void OnStatusFilterIndexChanged(int value) => PushFilters();

    partial void OnLineFilterIndexChanged(int value) => PushFilters();
}
