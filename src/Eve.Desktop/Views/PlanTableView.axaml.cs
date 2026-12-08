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
