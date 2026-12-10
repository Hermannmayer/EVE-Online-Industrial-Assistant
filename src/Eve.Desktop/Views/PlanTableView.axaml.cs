using Avalonia.Input.Platform;
using System.Linq;
using System.Collections.Generic;
using System.Collections;
using System.Windows.Input;
using Avalonia;
using Avalonia.VisualTree;
using Avalonia.Interactivity;
using Avalonia.Input;
using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Plans;
using Microsoft.Extensions.Logging;

namespace Eve.Desktop.Views;

/// <summary>工业计划页视图（20 列）。</summary>
/// <remarks>
/// <para>
/// 列宽与 <see cref="Eve.Presentation.Tables.TableState"/> 的同步写在 code-behind 而不是 XAML：
/// 20 个 <c>DataGridTextColumn.Width</c> 逐个双向绑定既啰嗦又容易漏一个，
/// 而「按列主键把 DataGridColumn 与 TableColumnState 对上」集中做一次就够。
/// </para>
/// <para>
/// **为什么不在宽度变化时立刻存盘**：Avalonia 12 的 DataGrid 没有列宽变化事件
/// （spike 阶段查过，只有 ColumnReordered / ColumnDisplayIndexChanged）。
/// 与其去 Hook 内部属性通知，不如在**离开页面时**统一落盘 —— 用户拖完列宽就要切页面，
/// 时机足够，而且不依赖任何内部实现。
/// </para>
/// </remarks>
public partial class PlanTableView : UserControl
{
    private PlanTableViewModel? _viewModel;

    /// <summary>菜单项（按添加顺序，供状态同步用）。</summary>
    /// <summary>菜单项按「它能做什么」索引，而不是按添加顺序。</summary>
    /// <remarks>
    /// 早先用下标同步可用状态，插入两项后 5 个菜单项的启用条件整体错位：
    /// 「添加备注」跟着「撤销启动」的判定走，「完成」跟着「编辑」的判定走。
    /// 菜单照样弹得出来，只是哪些能点全错 —— 按键名查表才不会因为增删项而静默错位。
    /// </remarks>
    private Dictionary<string, MenuItem> _menuItems = new(StringComparer.Ordinal);

    /// <summary>创建视图。</summary>
    public PlanTableView()
    {
        AvaloniaXamlLoader.Load(this);

        // New-plan dialog. The plan list is the only place a plan can be created, so the
        // entry point belongs here rather than on a global toolbar.
        this.FindControl<Button>("CreateButton")!.Click += OnCreatePlan;
        this.FindControl<Button>("EditButton")!.Click += OnEditPlan;

        // 右键命中测试只在鼠标点击时设置 ContextRow；用键盘选中行时它一直是空的，
        // 编辑/开工/撤销等按钮就都用不了。选中变化也必须同步。
        var planGrid = this.FindControl<DataGrid>("Grid");
        if (planGrid != null)
        {
            planGrid.SelectionChanged += OnGridSelectionChanged;
        }

        Interaction.GridClipboard.Attach(this.FindControl<DataGrid>("Grid")!);
        DataContextChanged += OnDataContextChanged;
        DetachedFromVisualTree += OnDetached;

        // 右键时把「被点的那一行」设为菜单目标。
        // **必须在 ContextMenu 打开前拿到行**：菜单项的 IsEnabled 绑定读的是
        // ViewModel 上的 CanXxx 属性，而那些属性依赖 ContextRow。
        // 不设的话菜单项会全部置灰（CanXxx 恒 false），看起来像功能没做。
        var grid = this.FindControl<DataGrid>("Grid");
        if (grid is not null)
        {
            grid.AddHandler(PointerPressedEvent, OnGridPointerPressed, RoutingStrategies.Tunnel);

            // **菜单用代码构建，不在 XAML 里声明**。
            // 试过 <DataGrid.ContextMenu> 两种位置（Columns 前后）都不弹出，
            // 且没有报错 —— 那是最难查的一类失败。
            // 代码构建的好处：能在这里设断点、能看到每项的实际状态。
            grid.ContextMenu = BuildRowMenu();

            // **验证用开关**：设 EVE_DEBUG_MENU=1 时，页面加载后自动选中第一行并打开菜单，
            // 把每项的状态写到文件。这样不依赖鼠标模拟就能验证菜单是否可构建、状态是否正确。
            // mouse_event 在这台机器上投递不到目标窗口（实测日志为空），
            // 所以需要一个不靠模拟点击的验证路径。
            if (Environment.GetEnvironmentVariable("EVE_DEBUG_MENU") == "1")
            {
                grid.Loaded += (_, _) => DumpMenuState(grid);
            }

            // 通用弹窗的 XAML 在编译期就验过语法，但 FindControl 取到 null 只有构造时才会炸。
            // 这个开关把两个窗都构一遍（不显示），结果写文件 —— 没有它，弹窗要等到
            // 用户真点到才发现打不开。
            if (Environment.GetEnvironmentVariable("EVE_DEBUG_DIALOG") == "1")
            {
                grid.Loaded += (_, _) => DumpDialogConstruction();
            }
        }
    }

    /// <summary>构建行右键菜单。</summary>
    /// <returns>菜单；ViewModel 为空时返回 null。</returns>
    /// <remarks>
    /// 项与可见条件照 v1 的 PlanTablePane.qml（先画 5 项核心的）。
    /// <para>
    /// **用代码构建而不是 XAML**：<c>&lt;DataGrid.ContextMenu&gt;</c> 在这里不生效，
    /// 放在 Columns 前后都试过、都不弹且不报错。代码构建能直接调试每项状态。
    /// </para>
    /// </remarks>
    private ContextMenu BuildRowMenu()
    {
        var menu = new ContextMenu();
        var items = new Dictionary<string, MenuItem>(StringComparer.Ordinal);
        _menuItems = items;

        MenuItem Add(string header, string commandName, string capability)
        {
            var item = new MenuItem { Header = header };
            item.Click += (_, _) =>
            {
                if (_viewModel is null)
                {
                    return;
                }

                // 通过反射拿命令：XAML 的 Binding 在这里用不了（没有 DataContext 链），
                // 而反射只有一处、命令名与生成的属性名一一对应，可读性够。
                var prop = _viewModel.GetType().GetProperty(commandName);
                if (prop?.GetValue(_viewModel) is ICommand cmd && cmd.CanExecute(null))
                {
                    cmd.Execute(null);
                }
            };

            items[capability] = item;
            menu.Items.Add(item);
            return item;
        }

        // 能力键必须互不相同：早先备料/备注/删除都用 "edit"，字典后写覆盖前写，
        // 实际只有最后一项被同步 —— 三者的启用条件恰好相同，所以 dump 也看不出来。
        Add("勾选/取消备料", "ToggleContextMaterialsReadyCommand", "materials");

        // 复制物品名：菜单项本身不带命令 —— 复制要碰剪贴板，那是 Avalonia 的事。
        var copyName = new MenuItem { Header = "复制物品名" };
        copyName.Click += OnCopyProductNameClick;
        items["copy-name"] = copyName;
        menu.Items.Add(copyName);

        // 备注走通用文本输入窗：直接在单元格里改会让「改了什么」无从确认，
        // 而备注一旦写错，下次看计划时没人记得原意。
        var notes = new MenuItem { Header = "添加备注" };
        notes.Click += OnEditNotesClick;
        items["notes"] = notes;
        menu.Items.Add(notes);

        // 母项调整：拆成子计划。先看预览再写 —— 写进去的行要手工删。
        var decompose = new MenuItem { Header = "母项调整（递归拆解）" };
        decompose.Click += OnDecomposeClick;
        items["decompose"] = decompose;
        menu.Items.Add(decompose);

        // 成本核算：数字都在计划行上，摊开给人看即可，不需要单独的查询或窗口。
        var breakdown = new MenuItem { Header = "查看核算" };
        breakdown.Click += OnShowCostBreakdownClick;
        items["cost"] = breakdown;
        menu.Items.Add(breakdown);

        menu.Items.Add(new Separator());

        Add("项目启动", "StartContextPlanCommand", "start");
        Add("撤销启动（返还材料）", "CancelContextPlanCommand", "cancel");
        Add("完成（待下线）", "CompleteContextPlanCommand", "complete");
        Add("下线入库", "DeliverContextPlanCommand", "deliver");
        Add("设为待生产（复用）", "ResetContextPlanCommand", "reset");

        menu.Items.Add(new Separator());

        Add("删除产线", "DeleteContextRowCommand", "delete");

        // 打开前刷新可用状态：菜单项没有 Binding，只能手工同步。
        menu.Opening += (_, _) => SyncMenuState(items);

        return menu;
    }

    /// <summary>把菜单状态写到文件（验证用）。</summary>
    /// <param name="grid">数据网格。</param>
    /// <remarks>
    /// 副作用：写临时文件。仅在 EVE_DEBUG_MENU=1 时调用。
    /// </remarks>
    private void DumpMenuState(DataGrid grid)
    {
        if (_viewModel is null || grid.ContextMenu is null)
        {
            return;
        }

        // 选中第一行，让 CanXxx 有依据。
        if (grid.ItemsSource is IEnumerable<PlanRowViewModel> rows)
        {
            var first = rows.FirstOrDefault();
            if (first is not null)
            {
                _viewModel.SetContextRow(first);
            }
        }

        SyncMenuState(_menuItems);

        var path = System.IO.Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "menu-state.log");

        var lines = new List<string>
        {
            $"CanEdit={_viewModel.CanEditContextRow} CanStart={_viewModel.CanStartContextRow} " +
            $"CanCancel={_viewModel.CanCancelContextRow} CanComplete={_viewModel.CanCompleteContextRow}",
        };

        foreach (var item in grid.ContextMenu.Items.OfType<MenuItem>())
        {
            lines.Add($"  {item.Header} | enabled={item.IsEnabled}");
        }


        System.IO.File.WriteAllLines(path, lines);
    }

    /// <summary>按当前目标行刷新菜单项可用性。</summary>
    /// <param name="items">菜单项，按能力键索引。</param>
    /// <remarks>纯内存操作，无副作用。</remarks>
    private void SyncMenuState(Dictionary<string, MenuItem> items)
    {
        if (_viewModel is null)
        {
            return;
        }

        Set("materials", _viewModel.CanEditContextRow);
        Set("copy-name", _viewModel.CanEditContextRow);
        Set("notes", _viewModel.CanEditContextRow);
        Set("delete", _viewModel.CanEditContextRow);
        Set("start", _viewModel.CanStartContextRow);
        Set("cancel", _viewModel.CanCancelContextRow);
        Set("complete", _viewModel.CanCompleteContextRow);
        Set("deliver", _viewModel.CanDeliverContextRow);
        Set("reset", _viewModel.CanResetContextRow);
        Set("cost", _viewModel.CanEditContextRow);
        Set("decompose", _viewModel.CanEditContextRow);

        void Set(string capability, bool enabled)
        {
            if (items.TryGetValue(capability, out var item))
            {
                item.IsEnabled = enabled;
            }
        }
    }

    /// <summary>Construct every reusable dialog and record whether that worked.</summary>
    /// <remarks>副作用：写临时文件。仅在 EVE_DEBUG_DIALOG=1 时调用。</remarks>
    private static void DumpDialogConstruction()
    {
        var path = System.IO.Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "dialog-construction.log");

        var lines = new List<string>();
        try
        {
            var input = new TextInputWindow(new Eve.Presentation.Dialogs.TextInputViewModel(
                "测试", "提示", "初始值", numeric: true));
            lines.Add($"TextInputWindow ok title={input.Title}");
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            lines.Add("TextInputWindow FAILED " + ex.GetType().Name + ": " + ex.Message);
        }

        try
        {
            var summary = new SummaryGridWindow(new Eve.Presentation.Dialogs.SummaryGridViewModel(
                "测试表", ["A", "B"], [["1", "2"]]));
            lines.Add($"SummaryGridWindow ok title={summary.Title}");
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            lines.Add("SummaryGridWindow FAILED " + ex.GetType().Name + ": " + ex.Message);
        }

        try
        {
            var search = new EntitySearchWindow(new Eve.Presentation.Dialogs.EntitySearchViewModel(
                "测试搜索", "挑一个", _ => [new Eve.Presentation.Dialogs.EntityRow(34, "三钛合金", "Tritanium")]));
            lines.Add($"EntitySearchWindow ok title={search.Title}");
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            lines.Add("EntitySearchWindow FAILED " + ex.GetType().Name + ": " + ex.Message);
        }
        try
        {
            var diff = new ImportDiffWindow(new Eve.Presentation.Dialogs.ImportDiffViewModel(
                "测试导入", "改动 3 条",
                [
                    new Eve.Presentation.Dialogs.DiffRow(Eve.Presentation.Dialogs.DiffKind.Added, "a", "", "1"),
                    new Eve.Presentation.Dialogs.DiffRow(Eve.Presentation.Dialogs.DiffKind.Modified, "b", "1", "2"),
                    new Eve.Presentation.Dialogs.DiffRow(Eve.Presentation.Dialogs.DiffKind.Removed, "c", "3", ""),
                ]));
            lines.Add($"ImportDiffWindow ok title={diff.Title}");
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            lines.Add("ImportDiffWindow FAILED " + ex.GetType().Name + ": " + ex.Message);
        }
        try
        {
            var hangar = new HangarSettingsWindow(new Eve.Presentation.Dialogs.HangarSettingsViewModel(null, null, null));
            lines.Add($"HangarSettingsWindow ok title={hangar.Title}");
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            lines.Add("HangarSettingsWindow FAILED " + ex.GetType().Name + ": " + ex.Message);
        }

        try
        {
            var launcher = new LauncherWindow(new Eve.Presentation.Dialogs.LauncherViewModel(null, null, null));
            lines.Add($"LauncherWindow ok title={launcher.Title}");
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            lines.Add("LauncherWindow FAILED " + ex.GetType().Name + ": " + ex.Message);
        }

        try
        {
            var decomposeWindow = new ParentDecomposeWindow(
                new Eve.Presentation.Dialogs.ParentDecomposeViewModel(0, null, null));
            lines.Add($"ParentDecomposeWindow ok title={decomposeWindow.Title}");
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            lines.Add("ParentDecomposeWindow FAILED " + ex.GetType().Name + ": " + ex.Message);
        }

        System.IO.File.WriteAllLines(path, lines);
    }

    /// <summary>右键按下时记录目标行。</summary>
    /// <param name="sender">事件源。</param>
    /// <param name="e">事件参数。</param>
    /// <remarks>
    /// 用**隧道阶段**：ContextMenu 的打开发生在冒泡阶段之后，
    /// 若在冒泡阶段处理，菜单可能已经按旧的 ContextRow 算过 IsEnabled 了。
    /// 副作用：写 ViewModel 的 ContextRow。
    /// </remarks>
    private void OnGridPointerPressed(object? sender, PointerPressedEventArgs e)
    {
        if (_viewModel is null || sender is not DataGrid grid)
        {
            return;
        }

        var point = e.GetCurrentPoint(grid);

        try
        {
            System.IO.File.AppendAllText(
                System.IO.Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "menu-debug.log"),
                $"[{DateTime.Now:HH:mm:ss}] right={point.Properties.IsRightButtonPressed}");
        }
        catch (System.IO.IOException)
        {
            // 调试日志写不了不影响功能。
        }

        if (!point.Properties.IsRightButtonPressed)
        {
            return;
        }

        // 命中测试找该坐标下的行容器，再取它的 DataContext。
        var source = e.Source as Visual;
        while (source is not null and not DataGridRow)
        {
            source = source.GetVisualParent();
        }

        if (source?.DataContext is PlanRowViewModel row)
        {
            _viewModel.SetContextRow(row);
        }
    }

    private void OnDataContextChanged(object? sender, EventArgs e)
    {
        _viewModel = DataContext as PlanTableViewModel;
        if (_viewModel is null)
        {
            return;
        }

        // 首次拿到 ViewModel 时加载数据。**漏了这一步页面就是空白的** ——
        // 构造期不再查库（否则启动要串行跑完所有页面），加载时机移到这里。
        AttachedToVisualTree += (_, _) => _viewModel?.EnsureLoaded();
        if (VisualRoot is not null)
        {
            // 已经挂在树上（切换页面回来时常见），立刻加载。
            _viewModel.EnsureLoaded();
        }

        var grid = this.FindControl<DataGrid>("Grid");
        if (grid is null)
        {
            return;
        }

        // 状态 → 视图：把记住的列宽/显隐套回列上。
        foreach (var column in grid.Columns)
        {
            if (column.Tag is not string key
                || !_viewModel.Layout.TryGetColumn(key, out var state)
                || state is null)
            {
                continue;
            }

            if (state.Width > 0)
            {
                column.Width = new DataGridLength(state.Width);
            }

            column.IsVisible = state.IsVisible;
        }
    }

    /// <summary>离开可视化树时把当前列宽写回状态并存盘。</summary>
    /// <remarks>
    /// 即使一列都没拖过也保存一次 —— 这样首次打开页面就会产生布局文件，
    /// 用户下次打开时列宽/显隐/排序能原样恢复，而不是「用过一次才生效」。
    /// </remarks>
    private void OnDetached(object? sender, EventArgs e)
    {
        if (_viewModel is null)
        {
            return;
        }

        var grid = this.FindControl<DataGrid>("Grid");
        if (grid is not null)
        {
            foreach (var column in grid.Columns)
            {
                if (column.Tag is string key && column.ActualWidth > 0)
                {
                    _viewModel.Layout.SetWidth(key, column.ActualWidth);
                }
            }
        }

        _viewModel.PersistLayout();
    }


    /// <summary>Open the new-plan dialog.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// The dialog owns its own view model: it needs the plan writer plus an item lookup,
    /// and passing those through the page would leak dialog concerns into the list.
    /// On success the list reloads so the new row appears without a manual refresh.
    /// </remarks>
    private async void OnCreatePlan(object? sender, RoutedEventArgs e)
    {
        if (_viewModel is null)
        {
            return;
        }

        var dialog = new CreatePlanWindow
        {
            DataContext = new CreatePlanViewModel(_viewModel.Repository, null, _viewModel.Reload),
        };

        if (TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        await dialog.ShowDialog(owner);
    }


    /// <summary>Edit the selected plan.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// The dialog writes the field changes and the recalculated totals together, so the
    /// profit shown afterwards always matches the runs and ME it was derived from.
    /// </remarks>
    private async void OnEditPlan(object? sender, RoutedEventArgs e)
    {
        if (_viewModel?.ContextRow is not { } row
            || _viewModel.PlanEdit is null
            || TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var dialog = new PlanEditWindow
        {
            DataContext = new PlanEditViewModel(
                row.Id,
                row.Runs,
                row.Parallels,
                row.MeLevel,
                row.TeLevel,
                row.Notes,
                row.CharacterName,
                _viewModel.PlanEdit,
                _viewModel.Reload),
        };

        await dialog.ShowDialog(owner);
    }
    /// <summary>Keep the context row in sync with the grid selection.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// The right-click hit test only fires for mouse input. Without this, selecting a row
    /// with the keyboard leaves every row-scoped command unavailable for no visible reason.
    /// </remarks>
    private void OnGridSelectionChanged(object? sender, SelectionChangedEventArgs e)
    {
        if (sender is DataGrid { SelectedItem: PlanRowViewModel row })
        {
            _viewModel?.SetContextRow(row);
        }
    }
    /// <summary>Open the parent-decomposition dialog for the current row.</summary>
    /// <param name="sender">The menu item.</param>
    /// <param name="e">Event args.</param>
    private async void OnDecomposeClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (_viewModel?.CreateDecomposeViewModel() is not { } model
            || TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var dialog = new ParentDecomposeWindow(model);
        var created = await dialog.ShowDialog<int>(owner);
        if (created > 0)
        {
            _viewModel.Reload();
        }
    }

    /// <summary>Show the plan's cost breakdown in the shared table dialog.</summary>
    /// <param name="sender">The menu item.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// Reuses <see cref="SummaryGridWindow"/> rather than a dedicated window: the numbers are
    /// already on the row, so a bespoke layout would be a second rendering of the same values
    /// and the two would eventually disagree.
    /// </remarks>
    private async void OnShowCostBreakdownClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (_viewModel?.ContextRow is not { } row || TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var dialog = new SummaryGridWindow(Eve.Presentation.Plans.PlanCostBreakdown.Build(row));
        await dialog.ShowDialog(owner);
    }

    /// <summary>Ask for a note in the shared text-input dialog, then save it.</summary>
    /// <param name="sender">The menu item.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// Cancelling leaves the existing note untouched: an empty box closing on OK would
    /// otherwise wipe a note the user meant to keep.
    /// </remarks>
    private async void OnEditNotesClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (_viewModel is null || TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var dialog = new TextInputWindow(new Eve.Presentation.Dialogs.TextInputViewModel(
            "添加备注",
            "给这条计划写一句备注（留空会清空现有备注）。",
            _viewModel.ContextNotesInput ?? string.Empty,
            numeric: false,
            allowEmpty: true));

        var result = await dialog.ShowDialog<string?>(owner);
        if (result is null)
        {
            return;
        }

        _viewModel.ContextNotesInput = result;
        _viewModel.SetContextNotes();
    }

    /// <summary>Copy the selected plan's product name to the clipboard.</summary>
    /// <param name="sender">The menu item.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// What gets copied is the <b>product</b> name, not the blueprint: the user pastes it
    /// into the in-game market search or a contract, where the finished item is what is
    /// searched for.
    /// </remarks>
    private async void OnCopyProductNameClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (_viewModel is null)
        {
            return;
        }

        var name = _viewModel.ContextProductName;
        if (string.IsNullOrEmpty(name))
        {
            _viewModel.MenuStatus = "这一行没有物品名可复制。";
            return;
        }

        var topLevel = Avalonia.Controls.TopLevel.GetTopLevel(this);
        if (topLevel?.Clipboard is null)
        {
            _viewModel.MenuStatus = "剪贴板不可用。";
            return;
        }

        try
        {
            await topLevel.Clipboard.SetTextAsync(name);
            _viewModel.MenuStatus = $"已复制「{name}」。";
        }
        catch (InvalidOperationException)
        {
            _viewModel.MenuStatus = "复制失败（剪贴板可能被占用）。";
        }
    }
}
