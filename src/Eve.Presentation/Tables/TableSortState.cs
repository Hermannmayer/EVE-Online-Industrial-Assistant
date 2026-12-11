// 表格排序状态：单级排序描述与多级排序列表，供 ViewModel 持有并在视图重建后回放。
namespace Eve.Presentation.Tables;

/// <summary>排序方向。</summary>
public enum TableSortDirection
{
    /// <summary>升序：按该列键类型的默认比较器从小到大。</summary>
    Ascending,

    /// <summary>降序：按该列键类型的默认比较器从大到小。</summary>
    Descending,
}

/// <summary>
/// 单列排序描述：只记录「按哪一列、朝哪个方向」，不持有数据，也不保存排序结果。
/// </summary>
/// <param name="ColumnKey">列主键，须与 TableColumnState.Key 对应；列不存在时调用方应忽略该级排序。</param>
/// <param name="Direction">排序方向。</param>
public sealed record TableSortState(string ColumnKey, TableSortDirection Direction)
{
    /// <summary>返回同一列方向相反的排序描述。</summary>
    /// <returns>新的排序描述，原对象不变；升序转降序、降序转升序。</returns>
    public TableSortState NextDirection()
        => this with
        {
            Direction = Direction == TableSortDirection.Ascending
                ? TableSortDirection.Descending
                : TableSortDirection.Ascending,
        };

    /// <summary>
    /// 按该列键对行集排序，供调用方在内存中产生可见顺序。
    /// </summary>
    /// <param name="rows">待排序的行；传入序列本身不被修改。</param>
    /// <param name="keySelector">把行映射到该列参与比较的键。</param>
    /// <typeparam name="TRow">行数据类型。</typeparam>
    /// <typeparam name="TKey">排序键类型，须可比较。</typeparam>
    /// <returns>排序后的新列表；空输入得到空列表，相等键保持相对顺序（稳定排序）。</returns>
    /// <exception cref="ArgumentNullException"><paramref name="rows"/> 或 <paramref name="keySelector"/> 为 null。</exception>
    public IReadOnlyList<TRow> ApplyTo<TRow, TKey>(IEnumerable<TRow> rows, Func<TRow, TKey> keySelector)
        where TKey : IComparable<TKey>
    {
        ArgumentNullException.ThrowIfNull(rows);
        ArgumentNullException.ThrowIfNull(keySelector);

        return Direction == TableSortDirection.Ascending
            ? [.. rows.OrderBy(keySelector)]
            : [.. rows.OrderByDescending(keySelector)];
    }

    /// <summary>智能首点排序切换：支持数值列首次点击默认降序（如合同表），文本列默认升序。</summary>
    public static TableSortState ToggleSort(
        TableSortState? current,
        string columnKey,
        bool isNumeric,
        bool numericFirstDesc = false)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(columnKey);

        if (current is not null && string.Equals(current.ColumnKey, columnKey, StringComparison.Ordinal))
        {
            return current.NextDirection();
        }

        var initialDirection = numericFirstDesc && isNumeric
            ? TableSortDirection.Descending
            : TableSortDirection.Ascending;
        return new TableSortState(columnKey, initialDirection);
    }

    /// <summary>值类型可空键排序（null 与 NaN 无论升降序恒排表尾，绝不以 0 冒充）。</summary>
    public static IReadOnlyList<TRow> SortWithNullsLast<TRow, TKey>(
        IEnumerable<TRow> rows,
        Func<TRow, TKey?> keySelector,
        bool descending)
        where TKey : struct, IComparable<TKey>
    {
        ArgumentNullException.ThrowIfNull(rows);
        ArgumentNullException.ThrowIfNull(keySelector);

        var present = new List<(TRow Row, TKey Key)>();
        var missing = new List<TRow>();

        foreach (var row in rows)
        {
            var key = keySelector(row);
            if (!key.HasValue || IsNaN(key.Value))
            {
                missing.Add(row);
            }
            else
            {
                present.Add((row, key.Value));
            }
        }

        var ordered = descending
            ? present.OrderByDescending(x => x.Key).Select(x => x.Row)
            : present.OrderBy(x => x.Key).Select(x => x.Row);

        var result = new List<TRow>(present.Count + missing.Count);
        result.AddRange(ordered);
        result.AddRange(missing);
        return result;
    }

    /// <summary>引用类型可空键排序（null 无论升降序恒排表尾）。</summary>
    public static IReadOnlyList<TRow> SortWithNullsLast<TRow, TKey>(
        IEnumerable<TRow> rows,
        Func<TRow, TKey?> keySelector,
        bool descending,
        IComparer<TKey>? comparer = null)
        where TKey : class
    {
        ArgumentNullException.ThrowIfNull(rows);
        ArgumentNullException.ThrowIfNull(keySelector);

        var present = new List<(TRow Row, TKey Key)>();
        var missing = new List<TRow>();

        foreach (var row in rows)
        {
            var key = keySelector(row);
            if (key is null)
            {
                missing.Add(row);
            }
            else
            {
                present.Add((row, key));
            }
        }

        var cmp = comparer ?? Comparer<TKey>.Default;
        var ordered = descending
            ? present.OrderByDescending(x => x.Key, cmp).Select(x => x.Row)
            : present.OrderBy(x => x.Key, cmp).Select(x => x.Row);

        var result = new List<TRow>(present.Count + missing.Count);
        result.AddRange(ordered);
        result.AddRange(missing);
        return result;
    }

    private static bool IsNaN<TKey>(TKey value) where TKey : struct
        => value switch
        {
            double d => double.IsNaN(d),
            float f => float.IsNaN(f),
            _ => false,
        };
}

/// <summary>
/// 多级排序描述：列表顺序即比较优先级，索引 0 为主排序，其后逐级决定相等行的先后。
/// 不持有数据，也不执行排序；空列表表示不排序，行保持数据源顺序。
/// </summary>
public sealed class TableSortDescription : IReadOnlyList<TableSortState>
{
    private readonly List<TableSortState> _levels = [];

    /// <summary>排序级数；0 表示未排序。</summary>
    public int Count => _levels.Count;

    /// <summary>是否未指定任何排序级。</summary>
    public bool IsEmpty => _levels.Count == 0;

    /// <summary>按优先级取排序级。</summary>
    /// <param name="index">优先级下标，0 为主排序。</param>
    /// <returns>该级排序描述。</returns>
    /// <exception cref="ArgumentOutOfRangeException"><paramref name="index"/> 不在 [0, Count) 内。</exception>
    public TableSortState this[int index] => _levels[index];

    /// <summary>整体替换排序级。就地修改此对象，不换实例。</summary>
    /// <param name="levels">新的排序级，按优先级排列；传入序列会被立即复制，此后修改该序列不影响本对象。空序列表示不排序。</param>
    /// <exception cref="ArgumentNullException"><paramref name="levels"/> 为 null。</exception>
    /// <exception cref="ArgumentException"><paramref name="levels"/> 中同一列主键出现多次。</exception>
    public void Replace(IEnumerable<TableSortState> levels)
    {
        ArgumentNullException.ThrowIfNull(levels);

        var incoming = levels.ToList();
        var seen = new HashSet<string>(incoming.Count, StringComparer.Ordinal);
        foreach (var level in incoming)
        {
            if (!seen.Add(level.ColumnKey))
            {
                throw new ArgumentException($"排序列重复：{level.ColumnKey}。", nameof(levels));
            }
        }

        _levels.Clear();
        _levels.AddRange(incoming);
    }

    /// <summary>清空全部排序级，回到不排序；实例保持不变。</summary>
    public void Clear() => _levels.Clear();

    /// <summary>导出按优先级排列的排序级快照，用于持久化。</summary>
    /// <returns>与当前内容等值的独立数组；此后修改本对象不影响它。</returns>
    public IReadOnlyList<TableSortState> ToList() => [.. _levels];

    /// <summary>按列主键查找排序级。</summary>
    /// <param name="columnKey">列主键。</param>
    /// <param name="sort">找到时写入该级排序描述，否则为 null。</param>
    /// <returns>该列是否存在排序级。</returns>
    public bool TryGet(string columnKey, out TableSortState? sort)
    {
        foreach (var level in _levels)
        {
            if (string.Equals(level.ColumnKey, columnKey, StringComparison.Ordinal))
            {
                sort = level;
                return true;
            }
        }

        sort = null;
        return false;
    }

    /// <summary>按优先级枚举排序级。</summary>
    /// <returns>排序级枚举器。</returns>
    public IEnumerator<TableSortState> GetEnumerator() => _levels.GetEnumerator();

    System.Collections.IEnumerator System.Collections.IEnumerable.GetEnumerator() => GetEnumerator();
}
