// 表格状态：按表格 ID 持有列状态集合与排序描述，所有变更就地作用于对象，不替换集合实例。
using System.Collections.ObjectModel;
using Eve.Presentation.Collections;

namespace Eve.Presentation.Tables;

/// <summary>一列首次初始化时的定义；不随运行期状态变化。</summary>
/// <param name="Key">列主键，跨会话稳定，不从表头文字推导。</param>
/// <param name="Header">表头文字。</param>
/// <param name="DefaultWidth">默认列宽；0 表示由视图按内容测量。</param>
/// <param name="DefaultVisible">默认是否可见。</param>
public sealed record TableColumnDefinition(string Key, string Header, double DefaultWidth, bool DefaultVisible = true);

/// <summary>
/// 表格的显示与排序状态：列集合、多级排序与持久化分区键（架构文档 §4.4、§5.3）。
/// 本类型不持有数据行，也不执行排序；它只保证「切列、改宽、排序」都只改状态对象，
/// 集合实例与列对象引用在操作前后保持不变，使视图不必重建。
/// </summary>
public sealed class TableState
{
    /// <summary>创建空状态的表格。</summary>
    /// <param name="tableId">持久化分区键，不同表格之间必须唯一。</param>
    /// <exception cref="ArgumentException"><paramref name="tableId"/> 为 null、空或仅空白。</exception>
    public TableState(string tableId)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(tableId);
        TableId = tableId;
    }

    /// <summary>按列定义创建并初始化状态的表格。</summary>
    /// <param name="tableId">持久化分区键，不同表格之间必须唯一。</param>
    /// <param name="definitions">列定义，顺序即初始显示顺序。</param>
    /// <exception cref="ArgumentException"><paramref name="tableId"/> 为 null、空或仅空白；或 <paramref name="definitions"/> 中列主键重复。</exception>
    /// <exception cref="ArgumentNullException"><paramref name="definitions"/> 为 null。</exception>
    public TableState(string tableId, IEnumerable<TableColumnDefinition> definitions)
        : this(tableId)
    {
        ArgumentNullException.ThrowIfNull(definitions);
        ResetToDefaults([.. definitions]);
    }

    /// <summary>持久化分区键，用于在同一份设置里区分不同表格的状态。</summary>
    public string TableId { get; }

    /// <summary>列状态集合。实例在表格生命周期内不变，增删与重排都就地完成。</summary>
    public ObservableCollection<TableColumnState> Columns { get; } = [];

    /// <summary>多级排序描述。实例不变，清空与替换都就地完成。</summary>
    public TableSortDescription Sort { get; } = new();

    /// <summary>按列主键查找列状态。</summary>
    /// <param name="key">列主键。</param>
    /// <param name="column">找到时写入列状态，否则为 null。</param>
    /// <returns>列是否存在。</returns>
    /// <exception cref="ArgumentNullException"><paramref name="key"/> 为 null。</exception>
    public bool TryGetColumn(string key, out TableColumnState? column)
    {
        ArgumentNullException.ThrowIfNull(key);

        foreach (var candidate in Columns)
        {
            if (string.Equals(candidate.Key, key, StringComparison.Ordinal))
            {
                column = candidate;
                return true;
            }
        }

        column = null;
        return false;
    }

    /// <summary>切换列可见性；隐藏不移出列集合，也不清除宽度与排序。</summary>
    /// <param name="key">列主键。</param>
    /// <returns>列是否存在；不存在时状态不变。</returns>
    /// <exception cref="ArgumentNullException"><paramref name="key"/> 为 null。</exception>
    public bool ToggleVisibility(string key)
    {
        if (!TryGetColumn(key, out var column) || column is null)
        {
            return false;
        }

        column.IsVisible = !column.IsVisible;
        return true;
    }

    /// <summary>把列从 <paramref name="fromIndex"/> 移到 <paramref name="toIndex"/>，并按新顺序重排所有列的显示序号。</summary>
    /// <param name="fromIndex">列当前下标，对应 <see cref="Columns"/> 的位置。</param>
    /// <param name="toIndex">移动后的目标下标；等于 <paramref name="fromIndex"/> 时只做序号校正。</param>
    /// <returns>是否发生移动；任一参数越界时返回 false 且状态不变。</returns>
    /// <remarks>只移动集合内的既有元素并改写 DisplayIndex，集合实例与列对象引用保持不变。</remarks>
    public bool MoveColumn(int fromIndex, int toIndex)
    {
        if (fromIndex < 0 || fromIndex >= Columns.Count || toIndex < 0 || toIndex >= Columns.Count)
        {
            return false;
        }

        if (fromIndex != toIndex)
        {
            Columns.Move(fromIndex, toIndex);
        }

        ApplyDisplayOrder();
        return true;
    }

    /// <summary>设置列宽。</summary>
    /// <param name="key">列主键。</param>
    /// <param name="width">列宽，0 表示由视图按内容测量；须为有限非负数。</param>
    /// <returns>列存在且宽度被接受时为 true；列不存在或宽度非法时返回 false 且状态不变。</returns>
    /// <exception cref="ArgumentNullException"><paramref name="key"/> 为 null。</exception>
    public bool SetWidth(string key, double width)
    {
        if (double.IsNaN(width) || double.IsInfinity(width) || width < 0d)
        {
            return false;
        }

        if (!TryGetColumn(key, out var column) || column is null)
        {
            return false;
        }

        column.Width = width;
        return true;
    }

    /// <summary>
    /// 点击列头排序：该列已是唯一排序列时反转方向，否则重置为按该列升序的单级排序。
    /// </summary>
    /// <param name="columnKey">列主键。</param>
    /// <returns>列是否存在；不存在时排序状态不变。</returns>
    /// <remarks>
    /// 本方法把描述收敛为单级排序，多级排序请直接调用 <see cref="TableSortDescription.Replace"/>。
    /// 只就地替换排序级，<see cref="Sort"/> 实例不变。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="columnKey"/> 为 null。</exception>
    public bool SetSort(string columnKey)
    {
        if (!TryGetColumn(columnKey, out _))
        {
            return false;
        }

        var isCurrentSingleSort = Sort.Count == 1
            && string.Equals(Sort[0].ColumnKey, columnKey, StringComparison.Ordinal);

        var next = isCurrentSingleSort
            ? Sort[0].NextDirection()
            : new TableSortState(columnKey, TableSortDirection.Ascending);

        Sort.Replace([next]);
        return true;
    }

    /// <summary>清除全部排序级，行恢复数据源顺序；不改变列状态。</summary>
    public void ClearSort() => Sort.Clear();

    /// <summary>
    /// 按列定义重置全部列状态：既有列就地改回默认值，缺失的列按定义顺序插入，定义之外的列移除。
    /// </summary>
    /// <param name="definitions">列定义，顺序即默认显示顺序；主键不得重复。</param>
    /// <remarks>
    /// 就地完成，<see cref="Columns"/> 实例不变；主键未变的列复用原对象，引用保持不变。
    /// 本方法不清除排序，排序由调用方按需调用 <see cref="ClearSort"/>。
    /// </remarks>
    /// <exception cref="ArgumentNullException"><paramref name="definitions"/> 为 null。</exception>
    /// <exception cref="ArgumentException"><paramref name="definitions"/> 中列主键重复。</exception>
    public void ResetToDefaults(IReadOnlyList<TableColumnDefinition> definitions)
    {
        ArgumentNullException.ThrowIfNull(definitions);

        var defaults = new List<TableColumnState>(definitions.Count);
        var seen = new HashSet<string>(definitions.Count, StringComparer.Ordinal);

        for (var index = 0; index < definitions.Count; index++)
        {
            var definition = definitions[index];
            if (!seen.Add(definition.Key))
            {
                throw new ArgumentException($"列主键重复：{definition.Key}。", nameof(definitions));
            }

            defaults.Add(TableColumnState.FromDefinition(definition, index));
        }

        KeyedList.Reconcile(
            Columns,
            defaults,
            column => column.Key,
            (existing, fresh) =>
            {
                existing.Header = fresh.Header;
                existing.Width = fresh.Width;
                existing.DisplayIndex = fresh.DisplayIndex;
                existing.IsVisible = fresh.IsVisible;
            });
    }

    private void ApplyDisplayOrder()
    {
        for (var index = 0; index < Columns.Count; index++)
        {
            var column = Columns[index];
            if (column.DisplayIndex != index)
            {
                column.DisplayIndex = index;
            }
        }
    }
}
