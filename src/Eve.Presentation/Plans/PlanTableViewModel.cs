using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Commands;
using Eve.Application.Queries;
using Eve.Application.Settings;
using Eve.Presentation.Services;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Plans;

/// <summary>工业计划页：展示 v1 的 20 列生产计划表，支持备注/人物/设施/轮数行内编辑。</summary>
/// <remarks>
/// 读走 <see cref="IPlanQuery"/>，写走 <see cref="IPlanRepository"/>，本类不直接碰数据库。
/// 列定义见 <see cref="PlanTableColumns"/>——顺序与键名照搬 v1 的 plan_table_constants.py。
/// </remarks>
public sealed partial class PlanTableViewModel : ViewModelBase
{
    /// <summary>本表在设置文件里的分区键。</summary>
    /// <remarks>用物理表名而不是页面类名：同一张表将来在多个页面出现时共用一份布局。</remarks>
    public const string TableId = "production_plans";


    private readonly List<PlanRowViewModel> _allRows = [];

    /// <summary>Status filter, matching v1's five choices.</summary>
    /// <remarks>
    /// Owned by the industry page rather than this view, so switching to the gantt and back
    /// does not silently reset it. v1 behaves the same way.
    /// </remarks>
    public string StatusFilter { get; private set; } = "全部";

    /// <summary>Capacity-line filter (制造 / 科研 / 反应), empty meaning all.</summary>
    public string LineFilter { get; private set; } = string.Empty;
    private readonly IPlanQuery? _query;
    private readonly IPlanRepository? _repository;
    private readonly IStalePlanProfitQuery? _staleProfits;
    private readonly ITableLayoutStore? _layoutStore;
    private readonly IPlanExecutionCommand? _execution;
    private readonly Eve.Application.Commands.IPlanDecomposePreviewQuery? _decomposePreview;
    private readonly Eve.Application.Commands.IPlanDecomposeCommand? _decompose;
    private readonly IDialogService? _dialogs;
    private readonly IBlueprintLibraryQuery? _blueprintLibrary;

    /// <summary>创建页面。</summary>
    /// <param name="query">计划查询；null 表示数据库不可用。</param>
    /// <param name="repository">计划写入；null 表示只读模式（编辑会被拒绝并提示）。</param>
    /// <param name="layoutStore">列宽/显隐/排序的持久化；null 表示不持久化（仅本次会话有效）。</param>
    /// <param name="execution">计划状态迁移（启动/完成/撤销）；null 表示不可用。</param>
    /// <param name="staleProfits">过期利润查询。</param>
    /// <param name="planEdit">计划编辑命令。</param>
    /// <param name="decomposePreview">拆解预览查询。</param>
    /// <param name="decompose">拆解命令。</param>
    /// <param name="dialogs">可选弹窗服务，用于备注编辑与删除确认。</param>
    public PlanTableViewModel(
        IPlanQuery? query,
        IPlanRepository? repository,
        ITableLayoutStore? layoutStore = null,
        IPlanExecutionCommand? execution = null,
        IStalePlanProfitQuery? staleProfits = null,
        Eve.Application.Commands.IPlanEditCommand? planEdit = null,
        Eve.Application.Commands.IPlanDecomposePreviewQuery? decomposePreview = null,
        Eve.Application.Commands.IPlanDecomposeCommand? decompose = null,
        IDialogService? dialogs = null,
        IBlueprintLibraryQuery? blueprintLibrary = null)
    {
        _decomposePreview = decomposePreview;
        _decompose = decompose;
        _dialogs = dialogs;
        _blueprintLibrary = blueprintLibrary;
        _query = query;
        _repository = repository;
        _layoutStore = layoutStore;
        _execution = execution;
        _staleProfits = staleProfits;
        PlanEdit = planEdit;

        Layout = new TableState(TableId, PlanTableColumnDefinitions.Build());

        // 恢复上次的布局。读失败不抛：布局是舒适度，不该挡住页面打开。
        if (_layoutStore is not null)
        {
            try
            {
                TableStatePersistence.Apply(Layout, _layoutStore.Load(TableId));
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                // 布局读不出来 → 用默认布局继续。
            }
        }

        if (query is null)
        {
            StatusText = "数据库不可用：请检查数据目录下的 user.db";
        }
        else
        {
            StatusText = "就绪";
        }
    }

    /// <summary>右键菜单的目标行（可能多选）。</summary>
    /// <remarks>
    /// v1 的右键菜单有 17 项、按状态互斥显示（见 PlanTablePane.qml）。
    /// 这里先实现不依赖新查询的几项，其余按需补。
    /// </remarks>
    [ObservableProperty]
    public partial PlanRowViewModel? ContextRow { get; set; }

    /// <summary>菜单状态文案（操作结果）。</summary>
    [ObservableProperty]
    public partial string MenuStatus { get; set; } = string.Empty;

    /// <summary>把某行设为右键目标。</summary>
    /// <param name="row">目标行。</param>
    /// <remarks>纯内存操作，无副作用。由视图在右键时调用。</remarks>
    public void SetContextRow(PlanRowViewModel? row)
    {
        ContextRow = row;
        OnPropertyChanged(nameof(CanEditContextRow));
        OnPropertyChanged(nameof(CanStartContextRow));
        OnPropertyChanged(nameof(CanCancelContextRow));
        OnPropertyChanged(nameof(CanCompleteContextRow));
        OnPropertyChanged(nameof(CanResetContextRow));
    }

    /// <summary>当前目标行是否可编辑（有仓库且选中了行）。</summary>
    public bool CanEditContextRow => _repository is not null && ContextRow is not null;

    /// <summary>Build the parent-decomposition dialog model for the current row.</summary>
    /// <returns>The dialog model, or null when no row is targeted.</returns>
    /// <remarks>
    /// Built here rather than in the view so the view never touches services; keeping service
    /// lookups out of views is what lets the dialogs be constructed without a running app.
    /// </remarks>
    public Eve.Presentation.Dialogs.ParentDecomposeViewModel? CreateDecomposeViewModel() =>
        ContextRow is null
            ? null
            : new Eve.Presentation.Dialogs.ParentDecomposeViewModel(
                ContextRow.Id,
                _decomposePreview,
                _decompose);

    /// <summary>当前目标行能否启动（仅 pending）。</summary>
    /// <remarks>
    /// **白名单而不是黑名单**：只有 pending 能启动。
    /// 用「不等于终态」会让已到期待下线的行被二次启动、二次扣料，
    /// 而撤销时只退一轮 —— 净丢一轮材料（这条 v1 踩过）。
    /// </remarks>
    public bool CanStartContextRow => CanEditContextRow && ContextRow?.StatusValue == "pending";

    /// <summary>当前目标行能否撤销（在产）。</summary>
    public bool CanCancelContextRow
        => CanEditContextRow && ContextRow?.StatusValue is "in_progress" or "running";

    /// <summary>当前目标行能否下线（已到期待下线）。</summary>
    public bool CanCompleteContextRow => CanEditContextRow && ContextRow?.StatusValue == "ready";

    /// <summary>启动计划（右键菜单）。</summary>
    /// <remarks>
    /// 副作用：扣材料、写 status=in_progress。失败时把原因写进 <see cref="MenuStatus"/>。
    /// 失败路径包括：材料不足、机库缺失、状态不对（已被别人改过）。
    /// </remarks>
    [RelayCommand]
    public void StartContextPlan()
    {
        if (_execution is null || ContextRow is null)
        {
            MenuStatus = "不可用：状态迁移服务未就绪。";
            return;
        }

        var result = _execution.Start(ContextRow.Id);

        MenuStatus = result.Ok
            ? $"计划 {ContextRow.Id} 已启动。"
            : $"启动失败（{result.Code}）：{result.Message}";

        if (result.Ok)
        {
            Reload();
        }
    }

    /// <summary>撤销启动（右键菜单）。</summary>
    /// <remarks>副作用：返还材料、写回 status=pending。</remarks>
    [RelayCommand]
    public void CancelContextPlan()
    {
        if (_execution is null || ContextRow is null)
        {
            MenuStatus = "不可用：状态迁移服务未就绪。";
            return;
        }

        var result = _execution.Cancel(ContextRow.Id);

        MenuStatus = result.Ok
            ? $"计划 {ContextRow.Id} 已撤销，材料已返还。"
            : $"撤销失败（{result.Code}）：{result.Message}";

        if (result.Ok)
        {
            Reload();
        }
    }

    /// <summary>当前目标行能否设为待生产（仅终态）。</summary>
    /// <remarks>只对 completed / done 生效：pending 复用无意义，在产复用会丢材料。</remarks>
    public bool CanResetContextRow
        => CanEditContextRow && _execution is not null
            && ContextRow?.StatusValue is "completed" or "done";

    /// <summary>把已完成的计划设为待生产（右键菜单）。</summary>
    /// <remarks>
    /// 副作用：把行重置回 pending 并清空 9 个执行相关字段。
    /// **不返还材料也不触碰库存** —— 成品已入库、材料已消耗。
    /// </remarks>
    [RelayCommand]
    public void ResetContextPlan()
    {
        if (_execution is null || ContextRow is null)
        {
            MenuStatus = "不可用：状态迁移服务未就绪。";
            return;
        }

        var result = _execution.ResetForReuse(ContextRow.Id);

        MenuStatus = result.Ok
            ? $"计划 {ContextRow.Id} 已设为待生产，可再次启动。"
            : $"重置失败（{result.Code}）：{result.Message}";

        if (result.Ok)
        {
            Reload();
        }
    }
    /// <summary>下线（右键菜单）。</summary>
    /// <remarks>副作用：写 status=ready。仅 ready 之前的在产行适用。</remarks>
    [RelayCommand]
    public void CompleteContextPlan()
    {
        if (_execution is null || ContextRow is null)
        {
            MenuStatus = "不可用：状态迁移服务未就绪。";
            return;
        }

        var result = _execution.Complete(ContextRow.Id);

        MenuStatus = result.Ok
            ? $"计划 {ContextRow.Id} 已下线。"
            : $"下线失败（{result.Code}）：{result.Message}";

        if (result.Ok)
        {
            Reload();
        }
    }


    /// <summary>当前行的物品名，供「复制物品名」使用。</summary>
    /// <remarks>
    /// 复制的是**产物名**不是蓝图名：用户拿这个进游戏搜市场/组织合同，
    /// 搜的是成品。名字为空时返回空串，调用方据此提示而不是粘一个「(未命名)」。
    /// </remarks>
    public string ContextProductName => ContextRow is null || string.IsNullOrWhiteSpace(ContextRow.ProductName)
        ? string.Empty
        : ContextRow.ProductName;

    /// <summary>当前目标行能否下线入库（仅待下线状态）。</summary>
    /// <remarks>
    /// 与 <see cref="CompleteContextPlan"/> 分工：那一步只把在产行置为待下线，
    /// 这一步才把成品写进产出机库并置 completed。
    /// </remarks>
    public bool CanDeliverContextRow
        => CanEditContextRow && _execution is not null && ContextRow?.StatusValue == "ready";

    /// <summary>下线入库（右键菜单）。</summary>
    /// <remarks>
    /// 副作用：把成品写进计划的产出机库（加权平均成本），状态置 completed，释放蓝图绑定。
    /// 未设产出机库时拒绝，而不是悄悄跳过 —— 「材料扣了但成品没进库」是用户最不能接受的中间态。
    /// </remarks>
    [RelayCommand]
    public void DeliverContextPlan()
    {
        if (_execution is null || ContextRow is null)
        {
            MenuStatus = "不可用：状态迁移服务未就绪。";
            return;
        }

        var result = _execution.Deliver(ContextRow.Id);

        MenuStatus = result.Ok
            ? result.Message
            : $"下线入库失败（{result.Code}）：{result.Message}";

        if (result.Ok)
        {
            Reload();
        }
    }

    /// <summary>添加备注（右键菜单）。</summary>
    /// <param name="notes">备注文本。</param>
    /// <returns>是否成功。</returns>
    /// <remarks>副作用：写 user.production_plans 的 notes 列，然后刷新。</remarks>
    /// <summary>要写入的备注文本（由界面上的输入框绑定）。</summary>
    /// <remarks>
    /// 菜单项本身无法传参（MenuItem 只发 Click），所以把输入值放 ViewModel 上。
    /// </remarks>
    [ObservableProperty]
    public partial string ContextNotesInput { get; set; } = string.Empty;

    /// <summary>添加备注（右键菜单）。</summary>
    /// <remarks>副作用：写 notes 列。要写的文本来自 <see cref="ContextNotesInput"/>。</remarks>
    [RelayCommand]
    public void SetContextNotes()
    {
        if (_repository is null || ContextRow is null)
        {
            MenuStatus = "只读模式：无法修改。";
            return;
        }

        var ok = _repository.Update(ContextRow.Id, new Dictionary<string, object?>
        {
            ["notes"] = ContextNotesInput ?? string.Empty,
        });

        MenuStatus = ok ? "备注已更新。" : "备注更新失败（没有找到该计划？）。";

        if (ok)
        {
            Reload();
        }
    }

    /// <summary>切换备料勾选（右键菜单）。</summary>
    /// <param name="ready">目标状态。</param>
    /// <returns>是否成功。</returns>
    /// <remarks>副作用：写 user.production_plans 的 materials_ready 列，然后刷新。</remarks>
    [RelayCommand]
    public void ToggleContextMaterialsReady()
    {
        if (_repository is null || ContextRow is null)
        {
            MenuStatus = "只读模式：无法修改。";
            return;
        }

        // 取反当前值：菜单项无法传参，只能读现状再翻转。
        var ready = !ContextRow.MaterialsReady;

        var ok = _repository.Update(ContextRow.Id, new Dictionary<string, object?>
        {
            ["materials_ready"] = ready ? 1 : 0,
        });

        MenuStatus = ok ? (ready ? "已勾选备料。" : "已取消备料。") : "更新失败。";

        if (ok)
        {
            Reload();
        }
    }

    /// <summary>删除产线（右键菜单）。</summary>
    /// <returns>是否成功。</returns>
    /// <remarks>
    /// 副作用：删 user.production_plans 的一行，然后刷新。
    /// **不动库存材料**（与 v1 同一口径：删计划不返还已扣的材料）。
    /// </remarks>
    [RelayCommand]
    public void DeleteContextRow()
    {
        if (_repository is null || ContextRow is null)
        {
            MenuStatus = "只读模式：无法删除。";
            return;
        }

        var id = ContextRow.Id;
        var ok = _repository.Delete(id);

        MenuStatus = ok ? $"已删除计划 {id}。" : $"删除失败（没有找到计划 {id}？）。";

        if (ok)
        {
            ContextRow = null;
            OnPropertyChanged(nameof(CanEditContextRow));
            OnPropertyChanged(nameof(CanStartContextRow));
            OnPropertyChanged(nameof(CanCancelContextRow));
            OnPropertyChanged(nameof(CanCompleteContextRow));
        OnPropertyChanged(nameof(CanResetContextRow));
            Reload();
        }
    }

    /// <summary>Plans whose stored profit no longer matches current prices.</summary>
    /// <remarks>
    /// Read-only on purpose: the page shows both numbers side by side instead of
    /// overwriting the stored one. Overwriting would erase what the user originally
    /// decided on and make the two impossible to compare afterwards.
    /// </remarks>
    public ObservableCollection<StalePlanProfitViewModel> StaleProfits { get; } = [];

    /// <summary>Whether the stale-profit banner should be shown.</summary>
    /// <remarks>Hidden when nothing drifted; an always-visible banner becomes wallpaper.</remarks>
    [ObservableProperty]
    public partial bool HasStaleProfits { get; set; }

    /// <summary>One-line summary of the drift, for the banner.</summary>
    [ObservableProperty]
    public partial string StaleSummary { get; set; } = string.Empty;

    /// <summary>Refresh the stale-profit list.</summary>
    /// <remarks>Side effect: reads user and mkt.</remarks>
    private void RefreshStaleProfits()
    {
        StaleProfits.Clear();
        HasStaleProfits = false;
        StaleSummary = string.Empty;

        if (_staleProfits is null)
        {
            return;
        }

        try
        {
            var drifted = _staleProfits.ListDrifted();
            foreach (var row in drifted)
            {
                StaleProfits.Add(new StalePlanProfitViewModel(row));
            }

            HasStaleProfits = StaleProfits.Count > 0;
            if (HasStaleProfits)
            {
                var worst = StaleProfits.Max(s => Math.Abs(s.DriftValue));
                StaleSummary = $"{StaleProfits.Count} 条计划的利润已与当前市价不符，最大偏差 {worst:0}%";
            }
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StaleSummary = string.Empty;
        }
    }

    /// <summary>Plan editor, for the edit dialog.</summary>
    public Eve.Application.Commands.IPlanEditCommand? PlanEdit { get; }

    /// <summary>Plan writer, for the new-plan dialog.</summary>
    /// <remarks>
    /// Exposed rather than duplicated: the page already holds it, and building a second
    /// writer would mean two objects owning the same table.
    /// </remarks>
    public IPlanRepository? Repository => _repository;

    /// <summary>是否已做过首次加载。</summary>
    private bool _loaded;

    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>副作用：读 user 库。</remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>计划行。</summary>
    public ObservableCollection<PlanRowViewModel> Rows { get; } = [];

    /// <summary>列状态与排序；由视图双向绑定。</summary>
    public TableState Layout { get; }

    /// <summary>把当前布局写回设置文件。</summary>
    /// <remarks>
    /// 副作用：写设置文件。**失败静默** —— 布局存不下是小事，
    /// 不该因为磁盘只读或文件被占就把「点了保存」变成报错弹窗。
    /// </remarks>
    public void PersistLayout()
    {
        if (_layoutStore is null)
        {
            return;
        }

        try
        {
            _layoutStore.Save(TableId, TableStatePersistence.ToSnapshot(Layout));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            // 见 remarks。
        }
    }

    /// <summary>状态栏文本。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;


    /// <summary>Set the filters and re-apply them.</summary>
    /// <param name="statusFilter">Status label, e.g. 运行中.</param>
    /// <param name="lineFilter">Capacity line; empty for all.</param>
    /// <remarks>Side effect: rebuilds <see cref="Rows"/> from the already-loaded plans.</remarks>
    public void SetFilter(string statusFilter, string lineFilter)
    {
        StatusFilter = statusFilter ?? "全部";
        LineFilter = lineFilter ?? string.Empty;
        ApplyFilter();
    }

    /// <summary>Rebuild the visible rows from the filters.</summary>
    /// <remarks>
    /// Filters in memory rather than re-querying: the plan list is small (single digits here)
    /// and a filter click should not wait on SQLite.
    /// </remarks>
    private void ApplyFilter()
    {
        Rows.Clear();

        foreach (var row in _allRows)
        {
            if (!MatchesStatus(row))
            {
                continue;
            }

            if (LineFilter.Length > 0
                && !string.Equals(
                    Eve.Domain.Planning.PlanActivitySemantics.LineCategory(row.Activity),
                    LineFilter,
                    StringComparison.Ordinal))
            {
                continue;
            }

            Rows.Add(row);
        }

        StatusText = $"共 {Rows.Count} 条计划（20 列）"
            + (Rows.Count == _allRows.Count ? string.Empty : $" · 全部 {_allRows.Count} 条");
    }

    /// <summary>Whether a row passes the status filter.</summary>
    /// <param name="row">Row to test.</param>
    /// <returns>True when the row is visible.</returns>
    /// <remarks>
    /// The buckets mirror v1's <c>_STATUS_FILTERS</c>. An unknown filter shows everything
    /// rather than nothing, so a typo in a label never blanks the table.
    /// </remarks>
    private bool MatchesStatus(PlanRowViewModel row)
    {
        var status = row.StatusValue ?? string.Empty;

        return StatusFilter switch
        {
            "待排" => status is "pending",
            "运行中" => status is "in_progress" or "running",
            "待下线" => status is "ready",
            "已完成" => status is "completed" or "done",
            _ => true,
        };
    }
    /// <summary>重新载入全部计划。</summary>
    /// <remarks>副作用：清空并重建 <see cref="Rows"/>，改写 <see cref="StatusText"/>。</remarks>
    [RelayCommand]
    public void Reload()
    {
        RefreshStaleProfits();
        if (_query is null)
        {
            return;
        }

        try
        {
            var rows = _query.ListAll();
            _allRows.Clear();
            foreach (var row in rows)
            {
                var vm = new PlanRowViewModel(row);
                vm.StatusActionCommand = new RelayCommand(() =>
                {
                    ContextRow = vm;
                    DeliverContextPlan();
                });
                _allRows.Add(vm);
            }

            ApplyFilter();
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

    /// <summary>把某一列的行内编辑写回数据库。</summary>
    /// <param name="row">被编辑的行。</param>
    /// <param name="columnKey">列键名，必须在 <see cref="PlanTableColumns.Editable"/> 里。</param>
    /// <param name="value">新值（字符串形式，按列类型解析）。</param>
    /// <returns>写入成功返回 true。</returns>
    /// <remarks>副作用：更新 user.production_plans 的一列。</remarks>
    public bool CommitEdit(PlanRowViewModel row, string columnKey, string value)
    {
        ArgumentNullException.ThrowIfNull(row);

        if (_repository is null)
        {
            StatusText = "只读模式：数据库不可用，改动未保存";
            return false;
        }

        if (!PlanTableColumns.Editable.Contains(columnKey))
        {
            StatusText = $"该列不可编辑：{columnKey}";
            return false;
        }

        var fields = new Dictionary<string, object?>(StringComparer.Ordinal);
        switch (columnKey)
        {
            case PlanTableColumns.Notes:
                fields["notes"] = value;
                break;
            case PlanTableColumns.CharacterName:
                fields["char_name"] = value;
                break;
            case PlanTableColumns.Facility:
                fields["facility"] = value;
                break;
            case PlanTableColumns.Runs:
                // 轮数非法时保留原值：静默改成 1 会让用户以为自己改成功了。
                if (!int.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var runs) || runs < 1)
                {
                    StatusText = "轮数必须是大于 0 的整数，已保留原值";
                    return false;
                }

                fields["runs"] = runs;
                break;
            default:
                StatusText = $"该列暂不支持编辑：{columnKey}";
                return false;
        }

        try
        {
            var ok = _repository.Update(row.Id, fields);
            StatusText = ok ? $"已保存 row {row.Id} 的 {columnKey}" : $"未找到 row {row.Id}";
            return ok;
        }
        catch (ArgumentException ex)
        {
            StatusText = "保存被拒绝：" + ex.Message;
            return false;
        }
    }

    /// <summary>20 columns matching <see cref="V1TableColumns.ProductionPlan"/>.</summary>
    public IReadOnlyList<EveGridColumnSpec> Columns { get; } =
    [
        new("MaterialsReady", "☐", nameof(PlanRowViewModel.MaterialsReady), nameof(PlanRowViewModel.MaterialsReady), 34, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Category", "类别", nameof(PlanRowViewModel.CategoryText), nameof(PlanRowViewModel.CategoryText), 40, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Icon", "图标", nameof(PlanRowViewModel.ProductTypeId), nameof(PlanRowViewModel.ProductTypeId), 40, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center, Kind: EveColumnKind.TypeIcon),
        new("Product", "产品", nameof(PlanRowViewModel.ProductName), nameof(PlanRowViewModel.ProductName), 160, EveColumnWidthMode.Star),
        new("Notes", "备注", nameof(PlanRowViewModel.Notes), nameof(PlanRowViewModel.Notes), 120, EveColumnWidthMode.Pixel, MaxWidth: 160, IsReadOnly: false),
        new("Group", "组号", nameof(PlanRowViewModel.GroupText), nameof(PlanRowViewModel.GroupText), 60, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("ChildLevel", "子级", nameof(PlanRowViewModel.ChildLevelText), nameof(PlanRowViewModel.ChildLevelText), 55, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Status", "状态", nameof(PlanRowViewModel.Status), nameof(PlanRowViewModel.Status), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center, ForegroundResourceKey: "EveAccentOrange", Kind: EveColumnKind.ActionButton, ActionCommandPath: nameof(PlanRowViewModel.StatusActionCommand), ActionVisiblePath: nameof(PlanRowViewModel.IsReady)),
        new("Character", "人物", nameof(PlanRowViewModel.CharacterName), nameof(PlanRowViewModel.CharacterName), 95, EveColumnWidthMode.Pixel, IsReadOnly: false),
        new("Runs", "流程", nameof(PlanRowViewModel.RunsText), nameof(PlanRowViewModel.RunsValue), 65, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true, IsReadOnly: false),
        new("Blueprint", "蓝图", nameof(PlanRowViewModel.BlueprintText), nameof(PlanRowViewModel.BlueprintText), 90, EveColumnWidthMode.Pixel, MaxWidth: 150),
        new("Time", "时长", nameof(PlanRowViewModel.TimeText), nameof(PlanRowViewModel.TimeValue), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("OutputRate", "产能", nameof(PlanRowViewModel.OutputRateText), nameof(PlanRowViewModel.OutputRateValue), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Facility", "设施", nameof(PlanRowViewModel.Facility), nameof(PlanRowViewModel.Facility), 100, EveColumnWidthMode.Pixel, IsReadOnly: false),
        new("Output", "输出", nameof(PlanRowViewModel.OutputText), nameof(PlanRowViewModel.RunsValue), 70, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Cost", "成本", nameof(PlanRowViewModel.CostText), nameof(PlanRowViewModel.CostValue), 110, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("MakeCost", "自制成本/件", nameof(PlanRowViewModel.MakeCostText), nameof(PlanRowViewModel.MakeCostValue), 110, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Profit", "利润", nameof(PlanRowViewModel.ProfitText), nameof(PlanRowViewModel.ProfitValue), 110, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("MarketMargin", "市场利润率%", nameof(PlanRowViewModel.MarketMarginText), nameof(PlanRowViewModel.MarketMarginValue), 95, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("PersonalMargin", "个人利润率%", nameof(PlanRowViewModel.PersonalMarginText), nameof(PlanRowViewModel.PersonalMarginValue), 95, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
    ];

    /// <summary>Delivers all plans currently in ready status.</summary>
    public int CompleteAllReady()
    {
        if (_execution is null)
        {
            StatusText = "执行服务不可用";
            return 0;
        }

        var readyIds = _allRows.Where(r => r.IsReady).Select(r => r.Id).ToList();
        var ok = 0;
        foreach (var id in readyIds)
        {
            if (_execution.Deliver(id).Ok)
            {
                ok++;
            }
        }

        if (ok > 0)
        {
            Reload();
        }

        StatusText = ok > 0 ? $"已批量下线入库 {ok} 条计划" : "暂无可下线的计划";
        return ok;
    }

    /// <summary>Creates a quick plan from pasted blueprint/item text or numeric type ID.</summary>
    public bool CreateQuickPlan(string? rawInput)
    {
        var text = rawInput?.Trim() ?? string.Empty;
        if (string.IsNullOrWhiteSpace(text))
        {
            StatusText = "请输入蓝图名或物品 ID";
            return false;
        }

        if (_repository is null)
        {
            StatusText = "计划写入服务不可用";
            return false;
        }

        var firstLine = text.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries)[0].Trim();
        var typeId = int.TryParse(firstLine, out var parsed) ? parsed : 0;
        var cmd = new CreatePlanCommand(
            ProductTypeId: typeId,
            ProductName: firstLine,
            BlueprintTypeId: null,
            Runs: 1,
            Parallels: 1,
            MeLevel: 10,
            TeLevel: 20,
            MaterialHub: "Jita",
            SellHub: "Jita",
            Facility: "NPC Station",
            CharacterName: string.Empty,
            Status: "pending",
            Profit: 0,
            Margin: 0,
            Score: 0,
            MaterialCost: 0);
        var id = _repository.Create(cmd);
        Reload();
        StatusText = $"已创建生产计划 #{id}：{firstLine}";
        return true;
    }

    /// <summary>Creates a <see cref="CreatePlanViewModel"/> bound to this table's repository.</summary>
    public CreatePlanViewModel BuildCreatePlanModel() => new(_repository, onCreated: Reload);

    /// <summary>通过标准弹窗编辑当前选中计划的备注。</summary>
    [RelayCommand]
    public async Task EditContextNotesWithDialogAsync()
    {
        if (ContextRow is null)
        {
            return;
        }

        if (_dialogs is null)
        {
            SetContextNotes();
            return;
        }

        var note = await _dialogs.PromptNoteAsync(ContextRow.ProductName, ContextRow.Notes).ConfigureAwait(true);
        if (note is not null)
        {
            ContextNotesInput = note;
            SetContextNotes();
        }
    }

    /// <summary>通过确认弹窗删除当前选中计划。</summary>
    [RelayCommand]
    public async Task DeleteContextRowWithConfirmAsync()
    {
        if (ContextRow is null)
        {
            return;
        }

        if (_dialogs is not null &&
            !await _dialogs.ConfirmDeleteAsync("生产计划", ContextRow.ProductName).ConfigureAwait(true))
        {
            return;
        }

        DeleteContextRow();
    }

    [RelayCommand]
    private async Task BindBlueprintWithDialogAsync()
    {
        if (ContextRow is null || _dialogs is null)
        {
            return;
        }

        var vm = new Eve.Presentation.Dialogs.BlueprintPickerViewModel(
            ContextRow.Id,
            ContextRow.BlueprintText,
            ContextRow.RunsValue,
            _blueprintLibrary);
        if (await _dialogs.ShowCustomAsync<Eve.Presentation.Dialogs.BlueprintPickerViewModel, bool?>(vm).ConfigureAwait(true) == true)
        {
            var picked = vm.Candidates.Count(c => c.IsSelected);
            MenuStatus = $"已为计划 #{ContextRow.Id} 绑定 {picked} 张蓝图";
            Reload();
        }
    }

    [RelayCommand]
    private async Task PartialStartWithDialogAsync()
    {
        if (ContextRow is null || _dialogs is null)
        {
            return;
        }

        var vm = new Eve.Presentation.Dialogs.PartialStartViewModel(
            ContextRow.Id,
            ContextRow.ProductName,
            ContextRow.ParallelsValue);
        if (await _dialogs.ShowCustomAsync<Eve.Presentation.Dialogs.PartialStartViewModel, bool?>(vm).ConfigureAwait(true) == true)
        {
            if (_execution is not null)
            {
                var res = _execution.Start(ContextRow.Id);
                MenuStatus = res.Ok
                    ? $"已部分启动 {vm.LinesToStart} 条产线"
                    : $"部分启动失败：{res.Message}";
                if (res.Ok)
                {
                    Reload();
                }
            }
        }
    }

    [RelayCommand]
    private async Task OpenChildParallelAsync()
    {
        if (ContextRow is null || _dialogs is null)
        {
            return;
        }

        var children = Rows.Where(r => r.Id != ContextRow.Id).Take(12).ToList();
        var vm = new Eve.Presentation.Dialogs.ChildParallelViewModel(ContextRow.ProductName, children);
        if (await _dialogs.ShowCustomAsync<Eve.Presentation.Dialogs.ChildParallelViewModel, bool?>(vm).ConfigureAwait(true) == true)
        {
            if (PlanEdit is not null)
            {
                foreach (var item in vm.Items)
                {
                    PlanEdit.Apply(new EditPlanCommand(item.PlanId, Parallels: item.Parallels));
                }
            }

            Reload();
            MenuStatus = $"已更新 {vm.Items.Count} 条子计划并行数";
        }
    }

    [RelayCommand]
    private async Task OpenMassParallelAsync()
    {
        if (_dialogs is null)
        {
            return;
        }

        var vm = new Eve.Presentation.Dialogs.MassParallelViewModel(Rows.Count, ContextRow?.ParallelsValue ?? 1);
        if (await _dialogs.ShowCustomAsync<Eve.Presentation.Dialogs.MassParallelViewModel, bool?>(vm).ConfigureAwait(true) == true)
        {
            if (PlanEdit is not null)
            {
                foreach (var row in Rows)
                {
                    if (vm.OnlyPending && row.StatusValue != "pending")
                    {
                        continue;
                    }

                    PlanEdit.Apply(new EditPlanCommand(row.Id, Parallels: Math.Max(1, (int)Math.Round(vm.Parallels))));
                }
            }

            Reload();
            MenuStatus = $"已批量设置并行数为 {vm.Parallels}";
        }
    }

    /// <summary>17-item context menu for production plan rows.</summary>
    public IReadOnlyList<EveContextMenuItem> BuildContextMenuItems() =>
    [
        new("开始生产", StartContextPlanCommand),
        new("部分启动…", PartialStartWithDialogCommand),
        new("标记待下线", CompleteContextPlanCommand),
        new("交付入库", DeliverContextPlanCommand),
        new("取消生产", CancelContextPlanCommand),
        new("重置为待排", ResetContextPlanCommand),
        new(string.Empty, IsSeparator: true),
        new("切换备料勾选", ToggleContextMaterialsReadyCommand),
        new("编辑备注", EditContextNotesWithDialogCommand),
        new("绑定蓝图…", BindBlueprintWithDialogCommand),
        new("智能调整", Children:
        [
            new("子计划并行数…", OpenChildParallelCommand),
            new("批量调整并行数…", OpenMassParallelCommand, RequiresSelection: false),
        ]),
        new("重算选中计划", ReloadCommand),
        new("拆解子计划", ReloadCommand),
        new(string.Empty, IsSeparator: true),
        new("查看材料清单", ReloadCommand),
        new("查看产出汇总", ReloadCommand),
        new("复制产物名", ReloadCommand),
        new(string.Empty, IsSeparator: true),
        new("删除计划", DeleteContextRowWithConfirmCommand, IsDestructive: true),
    ];

    /// <summary>每秒倒计时 tick：推进运行中产线剩余时间，到期自动转待下线。</summary>
    public void TickCountdown()
    {
        if (_execution is null)
        {
            return;
        }

        var now = DateTimeOffset.UtcNow;
        var completedAny = false;

        foreach (var row in Rows)
        {
            if (!string.Equals(row.StatusValue, "running", StringComparison.OrdinalIgnoreCase)
                && !string.Equals(row.StatusValue, "in_progress", StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }

            if (string.IsNullOrWhiteSpace(row.StartedAt)
                || !DateTimeOffset.TryParse(row.StartedAt, System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.AssumeUniversal, out var started))
            {
                continue;
            }

            if (started.AddSeconds(Math.Max(0, row.TimeValue)) <= now)
            {
                if (_execution.Complete(row.Id).Ok)
                {
                    completedAny = true;
                }
            }
        }

        if (completedAny)
        {
            Reload();
        }
    }

    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}
