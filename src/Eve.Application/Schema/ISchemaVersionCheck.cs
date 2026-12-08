namespace Eve.Application.Schema;

/// <summary>一个库的 schema 版本状态。</summary>
/// <param name="Alias">库别名（ref / mkt / user / bp）。</param>
/// <param name="Path">文件路径。</param>
/// <param name="ActualVersion">库里的 user_version。</param>
/// <param name="ExpectedVersion">本程序要求的版本。</param>
/// <param name="State">判定结果。</param>
public sealed record SchemaVersionStatus(
    string Alias,
    string Path,
    int ActualVersion,
    int ExpectedVersion,
    SchemaState State);

/// <summary>schema 版本判定结果。</summary>
public enum SchemaState
{
    /// <summary>版本与预期一致。</summary>
    Match,

    /// <summary>库比程序旧 —— 需要迁移，否则查询会 no such column。</summary>
    Older,

    /// <summary>库比程序新 —— 程序读不懂，可能缺列。</summary>
    Newer,

    /// <summary>不是 SQLite 库或读不出来。</summary>
    Unreadable,
}

/// <summary>检查四个库的 schema 版本。</summary>
/// <remarks>
/// <para>
/// **这是 v2 缺失的一道关键自检**：在此之前它只检查文件是否存在。
/// 用户把 v1 的老 user.db 拷过来、或把库从别的版本换回来，
/// 程序会正常启动，然后在某个页面查询时抛 `no such column` ——
/// 而错误信息完全不指向「你的库版本不对」。
/// </para>
/// <para>
/// 本接口只**检测并报告**，不做迁移：迁移是写操作，必须先有备份，
/// 而备份与迁移链本身尚未实现（见迁移计划 §13.3 的 P0 ⑥）。
/// 先让「版本不对」这件事可见，比让它静默崩溃有价值。
/// </para>
/// </remarks>
public interface ISchemaVersionCheck
{
    /// <summary>检查四个库。</summary>
    /// <returns>每个库一行；文件不存在时该库缺省不出现。</returns>
    /// <remarks>纯读取，无副作用。</remarks>
    IReadOnlyList<SchemaVersionStatus> Check();

    /// <summary>本程序要求的各库版本。</summary>
    /// <remarks>与 v1 的 DB_SCHEMA_VERSIONS 对齐。</remarks>
    IReadOnlyDictionary<string, int> Expected { get; }
}
