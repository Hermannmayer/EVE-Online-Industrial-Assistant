namespace Eve.Application.Settings;

/// <summary>单张表的持久化状态：列快照 + 排序级。</summary>
/// <param name="Columns">列快照，按显示顺序排列。</param>
/// <param name="Sort">排序级，按优先级排列；空表示不排序。</param>
public sealed record TableLayoutSnapshot(
    IReadOnlyList<TableColumnSnapshot> Columns,
    IReadOnlyList<TableSortSnapshot> Sort);

/// <summary>单列的持久化快照。</summary>
/// <param name="Key">列主键，跨会话稳定。</param>
/// <param name="Header">表头文字快照（仅供失配时诊断，不参与身份识别）。</param>
/// <param name="Width">列宽；0 表示按内容测量。</param>
/// <param name="DisplayIndex">显示序号。</param>
/// <param name="IsVisible">是否可见。</param>
public sealed record TableColumnSnapshot(
    string Key,
    string Header,
    double Width,
    int DisplayIndex,
    bool IsVisible);

/// <summary>单级排序的持久化快照。</summary>
/// <param name="ColumnKey">排序列主键。</param>
/// <param name="Descending">是否降序。</param>
public sealed record TableSortSnapshot(string ColumnKey, bool Descending);

/// <summary>表格布局的读写口。实现负责落盘，调用方只管给快照。</summary>
/// <remarks>
/// 按<b>表名</b>（而不是页面类型）做键：同一张表在多个页面出现时应共用一份布局，
/// 换页面不该把用户拖好的列宽丢掉。
/// </remarks>
public interface ITableLayoutStore
{
    /// <summary>读取某张表的布局。</summary>
    /// <param name="tableName">表名，如 <c>production_plans</c>。</param>
    /// <returns>布局快照；从未保存过时为 null。</returns>
    /// <remarks>纯读取，无副作用。</remarks>
    TableLayoutSnapshot? Load(string tableName);

    /// <summary>保存某张表的布局。</summary>
    /// <param name="tableName">表名。</param>
    /// <param name="layout">布局快照。</param>
    /// <remarks>副作用：写设置文件。实现应做到失败不抛给 UI —— 布局存不下不该让页面打不开。</remarks>
    void Save(string tableName, TableLayoutSnapshot layout);
}
