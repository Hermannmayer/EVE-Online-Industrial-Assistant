// 注意：Presentation.Tables.TableColumnSnapshot 与 Application.Settings.TableColumnSnapshot
// 同名但用途不同——前者是运行期的列状态快照，后者是可落盘的 DTO。
// 这里用别名把落盘那侧显式区分开，避免读代码的人以为是同一个类型。
using SettingsColumn = Eve.Application.Settings.TableColumnSnapshot;
using SettingsLayout = Eve.Application.Settings.TableLayoutSnapshot;
using SettingsSort = Eve.Application.Settings.TableSortSnapshot;

namespace Eve.Presentation.Tables;

/// <summary>把 <see cref="TableState"/> 与持久化快照互相转换。</summary>
/// <remarks>
/// <para>
/// 转换规则刻意「宽进严出」：
/// </para>
/// <list type="bullet">
/// <item><description>**读**：快照里出现、当前不存在的列直接忽略（列被删了，旧布局不该报错）；
/// 快照里缺失、当前存在的列保留默认值（新加的列不该因为布局旧而消失）。</description></item>
/// <item><description>**写**：只写当前列集合里真实存在的列。</description></item>
/// </list>
/// <para>
/// 这条规则让「代码升级后列变了」不会让用户丢布局或看到报错 —— 布局是舒适度，
/// 不是数据，任何情况下都不该挡住使用。
/// </para>
/// </remarks>
public static class TableStatePersistence
{
    /// <summary>把当前状态导出成可持久化的快照。</summary>
    /// <param name="state">表格状态。</param>
    /// <returns>列快照（按显示序号排列）与排序级的快照。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static SettingsLayout ToSnapshot(TableState state)
    {
        ArgumentNullException.ThrowIfNull(state);

        var columns = state.Columns
            .OrderBy(c => c.DisplayIndex)
            .Select(c => new SettingsColumn(c.Key, c.Header, c.Width, c.DisplayIndex, c.IsVisible))
            .ToList();

        var sort = state.Sort
            .Select(s => new SettingsSort(
                s.ColumnKey,
                s.Direction == TableSortDirection.Descending))
            .ToList();

        return new SettingsLayout(columns, sort);
    }

    /// <summary>把快照套用到当前状态；不认识的列忽略，缺失的列保留默认。</summary>
    /// <param name="state">表格状态。</param>
    /// <param name="snapshot">持久化快照；null 时不做任何事。</param>
    /// <remarks>副作用：就地修改列宽/可见性/显示序号与排序级。</remarks>
    public static void Apply(TableState state, SettingsLayout? snapshot)
    {
        ArgumentNullException.ThrowIfNull(state);

        if (snapshot is null)
        {
            return;
        }

        foreach (var saved in snapshot.Columns.OrderBy(c => c.DisplayIndex))
        {
            if (!state.TryGetColumn(saved.Key, out var column) || column is null)
            {
                // 快照里有、代码里已删的列：忽略。旧布局不该让程序报错。
                continue;
            }

            column.Width = saved.Width;
            column.IsVisible = saved.IsVisible;
        }

        // 显示顺序单独走一遍：MoveColumn 会重排全部 DisplayIndex，
        // 逐列赋值会留下重复序号。
        var desired = snapshot.Columns
            .OrderBy(c => c.DisplayIndex)
            .Select(c => c.Key)
            .Where(key => state.TryGetColumn(key, out _))
            .ToList();

        for (var target = 0; target < desired.Count; target++)
        {
            var current = -1;
            for (var i = 0; i < state.Columns.Count; i++)
            {
                if (string.Equals(state.Columns[i].Key, desired[target], StringComparison.Ordinal))
                {
                    current = i;
                    break;
                }
            }

            if (current >= 0 && current != target)
            {
                state.MoveColumn(current, target);
            }
        }

        // 排序：只接受仍然存在的列。整条丢失就不排序，好过留一个指向已删列的排序级。
        var levels = snapshot.Sort
            .Where(s => state.TryGetColumn(s.ColumnKey, out _))
            .Select(s => new TableSortState(
                s.ColumnKey,
                s.Descending ? TableSortDirection.Descending : TableSortDirection.Ascending))
            .ToList();

        state.Sort.Clear();
        if (levels.Count > 0)
        {
            state.Sort.Replace(levels);
        }
    }
}
