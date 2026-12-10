using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Input.Platform;
using Avalonia.Interactivity;
using Avalonia.Markup.Xaml;
using Avalonia.VisualTree;
using Eve.Presentation.Blueprints;

namespace Eve.Desktop.Views;

/// <summary>蓝图库页视图（v1 的 14 列 + 机库来源列）。</summary>
public partial class BlueprintLibraryView : UserControl
{
    /// <summary>创建视图。</summary>
    public BlueprintLibraryView()
    {
        AvaloniaXamlLoader.Load(this);

        // 首次显示时才查库：构造期查库会让启动串行跑完所有页面。
        AttachedToVisualTree += (_, _) =>
            (DataContext as Eve.Presentation.Blueprints.BlueprintLibraryViewModel)?.EnsureLoaded();

        // 双击复制单元格 / Ctrl+C 复制选中行（多选时按行拼成列）。
        // 放在 Load 之后，此时 Grid 已由 XAML 解析出来。
        this.FindControl<Button>("PasteImportButton")!.Click += OnPasteImport;

        var grid = this.FindControl<DataGrid>("Grid")!;
        grid.SelectionChanged += OnBpSelectionChanged;

        // **右键菜单用代码构建，不在 XAML 里声明。**
        // <DataGrid.ContextMenu> 在 Avalonia 12 里静默不弹出、也不报错 ——
        // PlanTableView 已经踩过一次。三个页面必须用同一套做法。
        grid.AddHandler(PointerPressedEvent, OnGridPointerPressed, RoutingStrategies.Tunnel);
        grid.ContextMenu = BuildRowMenu();

        Interaction.GridClipboard.Attach(grid);

        // 验证开关：不开鼠标也能确认菜单构建成功。
        if (Environment.GetEnvironmentVariable("EVE_DEBUG_MENU") == "1")
        {
            grid.Loaded += (_, _) => DumpMenuState(grid);
        }
    }

    /// <summary>Import blueprints copied from the game's blueprint list.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// Reads the clipboard, joins it to what the hangar already holds, and shows the review
    /// dialog. Nothing is written until the user confirms: a full sync deletes every stored
    /// blueprint the paste does not cover, so applying it silently would be destructive.
    /// </remarks>
    private async void OnPasteImport(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not BlueprintLibraryViewModel viewModel
            || viewModel.PasteQuery is null
            || TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var clipboard = owner.Clipboard;
        if (clipboard is null)
        {
            return;
        }

        // Avalonia 12 renamed this to TryGetTextAsync; there is no GetTextAsync on the
        // interface, and the extension lives in Avalonia.Input.Platform.
        var text = await clipboard.TryGetTextAsync();
        if (string.IsNullOrWhiteSpace(text))
        {
            return;
        }

        var plan = viewModel.PasteQuery.BuildReview(text, viewModel.SelectedHangarId);
        if (plan.Groups.Count == 0)
        {
            return;
        }

        var rows = plan.Groups.Select(group => new BlueprintReviewRowViewModel(
            group.BlueprintTypeId,
            group.Name,
            group.IsBpo,
            group.MeLevel,
            group.TeLevel,
            group.ClipRuns,
            group.Existing,
            plan.OccupiedRowIds));

        var dialog = new BlueprintReviewWindow
        {
            DataContext = new BlueprintReviewViewModel(
                viewModel.SelectedHangarId, rows, viewModel.SyncCommand, viewModel.Reload),
        };

        await dialog.ShowDialog(owner);
    }
    /// <summary>Keep the view model's selection in sync with the grid.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    private void OnBpSelectionChanged(object? sender, SelectionChangedEventArgs e)
    {
        if (sender is DataGrid grid
            && DataContext is Eve.Presentation.Blueprints.BlueprintLibraryViewModel viewModel)
        {
            viewModel.SelectedRows = grid.SelectedItems
                .OfType<Eve.Presentation.Blueprints.BlueprintRowViewModel>()
                .ToList();
        }
    }

    /// <summary>Delete the selected blueprints.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// Confirmed first: a delete cannot be undone from the UI, and it also clears the plan
    /// bindings that point at these rows.
    /// </remarks>
    private async void OnBpDelete(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not Eve.Presentation.Blueprints.BlueprintLibraryViewModel viewModel
            || viewModel.SelectedRows.Count == 0)
        {
            return;
        }

        if (TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var confirmed = await new Views.ConfirmWindow(
            "删除蓝图",
            $"确定删除选中的 {viewModel.SelectedRows.Count} 行蓝图？\n关联的计划绑定也会一并清除，此操作不可撤销。")
            .ShowDialog<bool>(owner);

        if (confirmed)
        {
            viewModel.DeleteSelected();
        }
    }

    /// <summary>Change the ME/TE level of the selected blueprints.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    private async void OnBpEditLevel(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not Eve.Presentation.Blueprints.BlueprintLibraryViewModel viewModel
            || viewModel.SelectedRows.Count == 0)
        {
            return;
        }

        if (TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var levels = await new Views.LevelInputWindow().ShowDialog<(int Me, int Te)?>(owner);
        if (levels is { } value)
        {
            viewModel.SetSelectedLevels(value.Me, value.Te);
        }
    }

    /// <summary>Move the selected blueprints to another hangar.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    private void OnBpMove(object? sender, RoutedEventArgs e)
    {
        if (DataContext is Eve.Presentation.Blueprints.BlueprintLibraryViewModel viewModel
            && viewModel.Hangars.Count > 0)
        {
            // Moving to the first other hangar is the only destination the page knows about
            // today; a picker can replace this once the hangar settings page exists.
            var target = viewModel.Hangars.FirstOrDefault(h => h.Id != viewModel.SelectedHangarId);
            if (target is not null)
            {
                viewModel.MoveSelectedTo(target.Id);
            }
        }
    }
    private readonly List<MenuItem> _menuItems = [];

    /// <summary>Build the row context menu.</summary>
    /// <returns>The menu.</returns>
    /// <remarks>
    /// Items mirror v1's blueprint row menu. Built in code because
    /// <c>&lt;DataGrid.ContextMenu&gt;</c> silently does not open in Avalonia 12.
    /// </remarks>
    private ContextMenu BuildRowMenu()
    {
        var menu = new ContextMenu();
        _menuItems.Clear();

        void Add(string header, EventHandler<RoutedEventArgs> handler)
        {
            var item = new MenuItem { Header = header };
            item.Click += (sender, args) =>
            {
                if (item.IsEnabled)
                {
                    handler(sender, args);
                }
            };
            _menuItems.Add(item);
            menu.Items.Add(item);
        }

        Add("删除行", OnBpDelete);
        menu.Items.Add(new Separator());
        Add("修改蓝图等级…", OnBpEditLevel);
        Add("修改蓝图所在机库…", OnBpMove);

        menu.Opening += (_, _) => SyncMenuState();

        return menu;
    }

    /// <summary>Refresh which items are usable for the current selection.</summary>
    private void SyncMenuState()
    {
        if (DataContext is not BlueprintLibraryViewModel viewModel)
        {
            return;
        }

        var hasRows = viewModel.SelectedRows.Count > 0;
        foreach (var item in _menuItems)
        {
            item.IsEnabled = hasRows;
        }
    }

    /// <summary>Right-click: remember which row the menu is about.</summary>
    private void OnGridPointerPressed(object? sender, PointerPressedEventArgs e)
    {
        if (sender is not DataGrid grid
            || !e.GetCurrentPoint(grid).Properties.IsRightButtonPressed)
        {
            return;
        }

        if (e.Source is Control source
            && source.FindAncestorOfType<DataGridRow>() is { DataContext: BlueprintRowViewModel row })
        {
            if (!grid.SelectedItems.Contains(row))
            {
                grid.SelectedItems.Clear();
                grid.SelectedItems.Add(row);
            }
        }
    }

    /// <summary>Write menu state to a temp file (verification only).</summary>
    private void DumpMenuState(DataGrid grid)
    {
        var lines = new List<string>
        {
            $"items={_menuItems.Count}",
            $"rows={(DataContext as BlueprintLibraryViewModel)?.Rows.Count ?? -1}",
            $"enabled={_menuItems.Count(i => i.IsEnabled)}",
        };

        File.WriteAllLines(Path.Combine(Path.GetTempPath(), "blueprint-menu.txt"), lines);
    }
}
