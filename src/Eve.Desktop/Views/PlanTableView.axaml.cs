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

    /// <summary>创建视图。</summary>
    public PlanTableView()
    {
        AvaloniaXamlLoader.Load(this);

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
        }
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
}
