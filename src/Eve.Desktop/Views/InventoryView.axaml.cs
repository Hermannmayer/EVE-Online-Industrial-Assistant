using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Input.Platform;
using Avalonia.Interactivity;
using Avalonia.Markup.Xaml;
using Avalonia.VisualTree;

namespace Eve.Desktop.Views;

/// <summary>库存页视图（v1 的 10 列 + 机库来源列）。</summary>
public partial class InventoryView : UserControl
{
    private readonly List<MenuItem> _menuItems = [];
    private Eve.Presentation.Inventory.InventoryViewModel? _viewModel;

    /// <summary>创建视图。</summary>
    public InventoryView()
    {
        AvaloniaXamlLoader.Load(this);

        // 双击复制单元格 / Ctrl+C 复制选中行（多选时按行拼成列）。
        Interaction.GridClipboard.Attach(this.FindControl<DataGrid>("Grid")!);

        // 导入按钮没有命令绑定（要读剪贴板，属视图职责），在这里挂事件。
        this.FindControl<Button>("ImportButton")!.Click += OnImportClick;

        var grid = this.FindControl<DataGrid>("Grid")!;
        grid.SelectionChanged += OnGridSelectionChanged;

        // **右键菜单用代码构建，不在 XAML 里声明。**
        // <DataGrid.ContextMenu> 写在 XAML 里静默不弹出、也不报错 ——
        // PlanTableView 已经踩过一次，两边必须用同一套做法，
        // 否则「功能做了但点不出来」这种失败最难查。
        grid.AddHandler(PointerPressedEvent, OnGridPointerPressed, RoutingStrategies.Tunnel);
        grid.ContextMenu = BuildRowMenu();

        // 首次显示时才查库，理由见 AssetView 的同名钩子。
        AttachedToVisualTree += (_, _) =>
        {
            _viewModel = DataContext as Eve.Presentation.Inventory.InventoryViewModel;
            _viewModel?.EnsureLoaded();
        };

        DataContextChanged += (_, _) =>
            _viewModel = DataContext as Eve.Presentation.Inventory.InventoryViewModel;

        // 验证开关：不开鼠标也能确认菜单构建成功、每项状态正确。
        if (Environment.GetEnvironmentVariable("EVE_DEBUG_MENU") == "1")
        {
            grid.Loaded += (_, _) => DumpMenuState(grid);
        }
    }

    /// <summary>Build the row context menu.</summary>
    /// <returns>The menu.</returns>
    /// <remarks>
    /// Items mirror v1's InvTableModel row menu: edit quantity, edit cost, delete, move, copy.
    /// The ones v2 does not implement yet are left out rather than shown disabled — a greyed
    /// item reads as "broken" while an absent item reads as "not built".
    /// </remarks>
    private ContextMenu BuildRowMenu()
    {
        var menu = new ContextMenu();
        _menuItems.Clear();

        void Add(string header, Action<Eve.Presentation.Inventory.InventoryViewModel> action)
        {
            var item = new MenuItem { Header = header };
            item.Click += (_, _) =>
            {
                if (_viewModel is not null && item.IsEnabled)
                {
                    action(_viewModel);
                }
            };
            _menuItems.Add(item);
            menu.Items.Add(item);
        }

        Add("编辑数量…", vm =>
        {
            if (vm.ContextRow is { } row)
            {
                vm.BeginQuantityEdit(row);
            }
        });

        Add("删除选中", vm => vm.DeleteSelected());

        menu.Items.Add(new Separator());

        Add("复制名称", vm =>
        {
            var text = vm.SelectedNamesText();
            if (text.Length > 0 && TopLevel.GetTopLevel(this)?.Clipboard is { } clipboard)
            {
                _ = clipboard.SetTextAsync(text);
            }
        });

        // 打开前刷新可用状态：菜单项没有 Binding，只能手工同步。
        menu.Opening += (_, _) => SyncMenuState();

        return menu;
    }

    /// <summary>Refresh which items are usable for the current selection.</summary>
    private void SyncMenuState()
    {
        if (_viewModel is null)
        {
            return;
        }

        foreach (var item in _menuItems)
        {
            item.IsEnabled = _viewModel.SelectedRows.Count > 0;
        }
    }

    /// <summary>Right-click: remember which row the menu is about.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// Runs in the tunnel phase so the row is known before the menu opens.
    /// Without this the menu items would all be disabled.
    /// </remarks>
    private void OnGridPointerPressed(object? sender, PointerPressedEventArgs e)
    {
        if (sender is not DataGrid grid
            || !e.GetCurrentPoint(grid).Properties.IsRightButtonPressed
            || _viewModel is null)
        {
            return;
        }

        if (e.Source is Control source
            && source.FindAncestorOfType<DataGridRow>() is { DataContext: Eve.Presentation.Inventory.InventoryRowViewModel row })
        {
            if (!grid.SelectedItems.Contains(row))
            {
                grid.SelectedItems.Clear();
                grid.SelectedItems.Add(row);
            }

            _viewModel.ContextRow = row;
        }
    }

    /// <summary>Write menu state to a temp file (verification only).</summary>
    /// <param name="grid">Data grid.</param>
    /// <remarks>Side effect: writes a temp file. Only when EVE_DEBUG_MENU=1.</remarks>
    private void DumpMenuState(DataGrid grid)
    {
        if (grid.ContextMenu is null)
        {
            return;
        }

        var lines = new List<string>
        {
            $"items={_menuItems.Count}",
            $"rows={_viewModel?.Rows.Count ?? -1}",
            $"selected={_viewModel?.SelectedRows.Count ?? -1}",
        };

        foreach (var item in _menuItems)
        {
            lines.Add($"  {item.Header} enabled={item.IsEnabled}");
        }

        File.WriteAllLines(Path.Combine(Path.GetTempPath(), "inventory-menu.txt"), lines);
    }

    /// <summary>Import the in-game inventory clipboard into the selected hangar.</summary>
    private async void OnImportClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not Eve.Presentation.Inventory.InventoryViewModel viewModel)
        {
            return;
        }

        var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
        if (clipboard is null)
        {
            return;
        }

        viewModel.ImportClipboard(await clipboard.TryGetTextAsync());
    }

    /// <summary>Keep the view model's selection in sync with the grid.</summary>
    private void OnGridSelectionChanged(object? sender, SelectionChangedEventArgs e)
    {
        if (sender is not DataGrid grid
            || DataContext is not Eve.Presentation.Inventory.InventoryViewModel viewModel)
        {
            return;
        }

        var selected = grid.SelectedItems
            .OfType<Eve.Presentation.Inventory.InventoryRowViewModel>()
            .ToList();

        viewModel.SelectedRows = selected;
        viewModel.ContextRow = selected.Count > 0 ? selected[0] : null;
    }
}