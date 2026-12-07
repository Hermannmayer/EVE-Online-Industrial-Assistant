// 表格列状态：单列的稳定主键、表头、宽度、显示序号与可见性，以及可序列化快照。
using CommunityToolkit.Mvvm.ComponentModel;

namespace Eve.Presentation.Tables;

/// <summary>
/// 单列的持久化状态。Key 标识列身份，DisplayIndex 只表示显示顺序，二者互不替代：
/// 重排列不会影响按 Key 保存的宽度、可见性与排序。
/// </summary>
public sealed partial class TableColumnState : ObservableObject
{
    /// <summary>列主键：跨会话稳定的字符串，不从表头文字或显示序号推导。</summary>
    /// <remarks>创建后不再修改；改名等于换了一列，按 Key 保存的宽度与排序会失去关联。</remarks>
    [ObservableProperty]
    public partial string Key { get; set; } = string.Empty;

    /// <summary>表头文字；可随本地化变化，不参与身份识别。</summary>
    [ObservableProperty]
    public partial string Header { get; set; } = string.Empty;

    /// <summary>列宽，单位与视图布局单位一致；0 表示由视图按内容测量，不是「隐藏」。</summary>
    [ObservableProperty]
    public partial double Width { get; set; }

    /// <summary>显示序号，从 0 开始；同一列集合内唯一，隐藏列同样占用序号。</summary>
    [ObservableProperty]
    public partial int DisplayIndex { get; set; }

    /// <summary>是否参与渲染；隐藏只改变可见性，不移出列集合，也不清除宽度与排序。</summary>
    [ObservableProperty]
    public partial bool IsVisible { get; set; } = true;

    /// <summary>按首次初始化列的默认定义创建列状态。</summary>
    /// <param name="definition">来源列定义，提供主键、表头、默认宽度与默认可见性。</param>
    /// <param name="displayIndex">该定义在列集合中的位置，从 0 开始。</param>
    /// <returns>新的列状态对象，尚未加入任何列集合。</returns>
    /// <exception cref="ArgumentNullException"><paramref name="definition"/> 为 null。</exception>
    public static TableColumnState FromDefinition(TableColumnDefinition definition, int displayIndex)
    {
        ArgumentNullException.ThrowIfNull(definition);

        return new TableColumnState
        {
            Key = definition.Key,
            Header = definition.Header,
            Width = definition.DefaultWidth,
            DisplayIndex = displayIndex,
            IsVisible = definition.DefaultVisible,
        };
    }

    /// <summary>由持久化快照重建列状态。</summary>
    /// <param name="snapshot">从设置文件读出的列快照。</param>
    /// <returns>新的列状态对象，尚未加入任何列集合。</returns>
    /// <exception cref="ArgumentNullException"><paramref name="snapshot"/> 为 null。</exception>
    public static TableColumnState FromSnapshot(TableColumnSnapshot snapshot)
    {
        ArgumentNullException.ThrowIfNull(snapshot);

        return new TableColumnState
        {
            Key = snapshot.Key,
            Header = snapshot.Header,
            Width = snapshot.Width,
            DisplayIndex = snapshot.DisplayIndex,
            IsVisible = snapshot.IsVisible,
        };
    }

    /// <summary>导出可序列化快照。</summary>
    /// <returns>与本列当前状态等值的独立快照；此后列状态变化不影响它。</returns>
    public TableColumnSnapshot ToSnapshot()
        => new(Key, Header, Width, DisplayIndex, IsVisible);
}

/// <summary>列状态的可序列化快照；只承载数据，不参与界面绑定。</summary>
/// <param name="Key">列主键，稳定字符串。</param>
/// <param name="Header">表头文字。</param>
/// <param name="Width">列宽；0 表示由视图按内容测量。</param>
/// <param name="DisplayIndex">显示序号，从 0 开始。</param>
/// <param name="IsVisible">是否可见。</param>
public sealed record TableColumnSnapshot(string Key, string Header, double Width, int DisplayIndex, bool IsVisible);
