// SpikeTableView 的视图行为：键控刷新前后量滚动偏移、深浅色切换、选中同步、选中行 TSV 复制、列头右键显隐列。

using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Input.Platform;
using Avalonia.Interactivity;
using Avalonia.Styling;
using Avalonia.Threading;
using Avalonia.VisualTree;
using Eve.Presentation.Spike;

namespace Eve.Desktop.Views;

public partial class SpikeTableView : UserControl
{
    private bool _headerMenuPending;

    public SpikeTableView()
    {
        InitializeComponent();

        // DataGrid 的行右键菜单挂在 ContextRequested（冒泡阶段触发）。列头右键时我们自己在
        // PointerPressed 里弹列显隐菜单，必须在这条路径上把 DataGrid 的那次请求吞掉，否则两个菜单同时出现。
        AddHandler(ContextRequestedEvent, OnContextRequested, RoutingStrategies.Tunnel);
    }

    /// <summary>
    /// 隧道阶段拦截 ContextRequested：仅当本次右键起点是列头（_headerMenuPending）时标记已处理，
    /// 阻止 DataGrid 再弹自己的行右键菜单。
    /// </summary>
    /// <param name="sender">页面根节点。</param>
    /// <param name="e">上下文请求参数。</param>
    /// <returns>无返回值。</returns>
    /// <remarks>副作用：把 ContextRequestedEventArgs.Handled 置为 true。</remarks>
    private void OnContextRequested(object? sender, ContextRequestedEventArgs e)
    {
        if (!_headerMenuPending)
        {
            return;
        }

        _headerMenuPending = false;
        e.Handled = true;
    }

    /// <summary>
    /// 键控刷新：刷新前读取 DataGrid 内第一个 ScrollViewer 的垂直偏移，刷新后在布局完成的 Background 优先级再读一次，
    /// 两次偏移交给 ViewModel 的 RecordScroll 记录。
    /// </summary>
    /// <param name="sender">「刷新（键控对账）」按钮。</param>
    /// <param name="e">路由事件参数，未使用。</param>
    /// <returns>无返回值。</returns>
    /// <remarks>副作用：重建行数据、改写 StatusText 与 MetricsText、回填滚动偏移指标。</remarks>
    private void OnRefreshClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not SpikeTableViewModel viewModel)
        {
            return;
        }

        var before = ReadVerticalOffset();
        viewModel.Refresh();
        Dispatcher.UIThread.Post(
            () => viewModel.RecordScroll(before, ReadVerticalOffset()),
            DispatcherPriority.Background);
    }

    /// <summary>
    /// Ctrl+R 快捷键：与「刷新（键控对账）」按钮同一路径，便于键盘操作与自动化验证。
    /// </summary>
    /// <param name="sender">页面根节点。</param>
    /// <param name="e">按键参数，用于判定 Ctrl+R。</param>
    /// <returns>无返回值。</returns>
    /// <remarks>副作用：命中时执行一次键控刷新并标记事件已处理。</remarks>
    private void OnKeyDown(object? sender, KeyEventArgs e)
    {
        if (e.Key == Key.R && e.KeyModifiers.HasFlag(KeyModifiers.Control))
        {
            OnRefreshClick(sender, e);
            e.Handled = true;
        }
    }

    /// <summary>
    /// 在深色与浅色主题变体之间切换。
    /// </summary>
    /// <param name="sender">「深/浅色」按钮。</param>
    /// <param name="e">路由事件参数，未使用。</param>
    /// <returns>无返回值。</returns>
    /// <remarks>副作用：改写 Application.RequestedThemeVariant，整个窗口立即重新应用主题。</remarks>
    private void OnToggleThemeClick(object? sender, RoutedEventArgs e)
    {
        var application = Avalonia.Application.Current;
        if (application is null)
        {
            return;
        }

        application.RequestedThemeVariant = application.RequestedThemeVariant == ThemeVariant.Dark
            ? ThemeVariant.Light
            : ThemeVariant.Dark;
    }

    /// <summary>
    /// 把 DataGrid 当前选中的行同步给 ViewModel。
    /// </summary>
    /// <param name="sender">DataGrid。</param>
    /// <param name="e">选中项变化参数，未使用。</param>
    /// <returns>无返回值。</returns>
    /// <remarks>副作用：更新 SelectedCount、右键动作的可用性与 StatusText。</remarks>
    private void OnSelectionChanged(object? sender, SelectionChangedEventArgs e)
    {
        if (DataContext is not SpikeTableViewModel viewModel)
        {
            return;
        }

        viewModel.UpdateSelection(Grid.SelectedItems.OfType<PlanRowViewModel>().ToList());
    }

    /// <summary>
    /// 双击时把选中行按 Id、Item、Quantity、UnitPriceText、Note 顺序拼成 TSV 写入系统剪贴板。
    /// </summary>
    /// <param name="sender">DataGrid。</param>
    /// <param name="e">双击参数，未使用。</param>
    /// <returns>无返回值；剪贴板写入以异步方式完成。</returns>
    /// <remarks>副作用：覆盖系统剪贴板内容；无选中行或取不到 TopLevel 的剪贴板时不写任何内容。</remarks>
    private async void OnGridDoubleTapped(object? sender, TappedEventArgs e)
    {
        var rows = Grid.SelectedItems.OfType<PlanRowViewModel>().ToList();
        if (rows.Count == 0)
        {
            return;
        }

        var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
        if (clipboard is null)
        {
            return;
        }

        var text = string.Join(
            "\n",
            rows.Select(row => string.Join("\t", new object?[] { row.Id, row.Item, row.Quantity, row.UnitPriceText, row.Note })));

        await clipboard.SetTextAsync(text);
    }

    /// <summary>
    /// 列头右键弹出列显隐菜单：每列一项勾选框，勾选后切换该列的 IsVisible。
    /// 非列头位置不处理，保留 DataGrid 自带的行右键菜单。
    /// </summary>
    /// <param name="sender">DataGrid。</param>
    /// <param name="e">指针按下参数，用于判定右键与命中的列头。</param>
    /// <returns>无返回值。</returns>
    /// <remarks>副作用：弹出 ContextMenu；勾选某列时先关闭菜单，再在下一轮调度中切换列可见性。</remarks>
    private void OnGridPointerPressed(object? sender, PointerPressedEventArgs e)
    {
        if (!e.GetCurrentPoint(this).Properties.IsRightButtonPressed)
        {
            return;
        }


        if (e.Source is not Visual source)
        {
            return;
        }

        var header = source.FindAncestorOfType<DataGridColumnHeader>(true);
        if (header is null)
        {
            return;
        }

        e.Handled = true;
        _headerMenuPending = true;

        // 切列会重建列布局，DataGrid 会把滚动位置复位到顶部；先记号锚点行，切完再滚回去。
        var anchorRowId = ReadAnchorRowId();
        var menu = new ContextMenu();
        var index = 0;
        foreach (var column in Grid.Columns)
        {
            var currentIndex = index++;
            var item = new MenuItem
            {
                Header = column.Header,
                ToggleType = MenuItemToggleType.CheckBox,
                IsChecked = column.IsVisible,
            };

            item.Click += (_, _) =>
            {
                menu.Close();
                Dispatcher.UIThread.Post(
                    () =>
                    {
                        column.IsVisible = !column.IsVisible;

                        if (DataContext is SpikeTableViewModel viewModel && currentIndex < viewModel.ColumnKeys.Count)
                        {
                            viewModel.RecordColumnVisibility(viewModel.ColumnKeys[currentIndex], column.IsVisible);
                        }

                        Dispatcher.UIThread.Post(() => RestoreAnchorRow(anchorRowId), DispatcherPriority.Background);
                    },
                    DispatcherPriority.Background);
            };

            menu.Items.Add(item);
        }

        menu.Closed += (_, _) => _headerMenuPending = false;
        menu.Open(header);
    }

    /// <summary>
    /// 读取 DataGrid 视觉树中第一个 ScrollViewer 的垂直偏移。
    /// </summary>
    /// <returns>垂直偏移（像素）；视觉树中没有 ScrollViewer 时返回 0。</returns>
    /// <remarks>只读，无副作用。</remarks>
    /// <summary>
    /// 取当前首个可见行的 Id，作为切列/刷新前的滚动锚点。
    /// </summary>
    /// <returns>首行 Id；视觉树里没有行时返回 0（表示不锚定）。</returns>
    /// <remarks>只读，无副作用。</remarks>
    private int ReadAnchorRowId()
    {
        var firstVisibleRow = Grid.GetVisualDescendants()
            .OfType<DataGridRow>()
            .Select(row => row.DataContext as PlanRowViewModel)
            .Where(row => row is not null)
            .OrderBy(row => row!.Id)
            .FirstOrDefault();

        return firstVisibleRow?.Id ?? 0;
    }

    /// <summary>
    /// 把表格滚回指定行，用于抵消极少见的「切列后滚动复位」。
    /// </summary>
    /// <param name="rowId">目标行 Id；0 表示不处理。</param>
    /// <returns>无返回值。</returns>
    /// <remarks>副作用：改变 DataGrid 的滚动位置。</remarks>
    private void RestoreAnchorRow(int rowId)
    {
        if (rowId <= 0 || DataContext is not SpikeTableViewModel viewModel)
        {
            return;
        }

        var anchor = viewModel.Rows.FirstOrDefault(row => row.Id == rowId);
        if (anchor is null || Grid.Columns.Count == 0)
        {
            return;
        }

        Grid.ScrollIntoView(anchor, Grid.Columns[0]);
    }

    private double ReadVerticalOffset()
    {
        var scrollViewer = Grid.GetVisualDescendants().OfType<ScrollViewer>().FirstOrDefault();
        if (scrollViewer is not null)
        {
            return scrollViewer.Offset.Y;
        }

        // DataGrid 12.1.2 的模板里没有 ScrollViewer（虚拟化由 RowsPresenter 直接驱动滚动条），
        // 因此退回「首个可见行的 Id」作为滚动位置代理：它能同样证明刷新前后滚动位置未变。
        var firstVisibleRow = Grid.GetVisualDescendants()
            .OfType<DataGridRow>()
            .Select(row => row.DataContext as PlanRowViewModel)
            .Where(row => row is not null)
            .OrderBy(row => row!.Id)
            .FirstOrDefault();

        return firstVisibleRow?.Id ?? 0;
    }
}
