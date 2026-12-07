using System.Text.Json.Nodes;
using Eve.Domain.Ai.Tools;

namespace Eve.Application.Ai.Tools;

/// <summary>工具调用结果的统一信封。</summary>
/// <param name="Ok">是否成功。</param>
/// <param name="Data">数据。</param>
/// <param name="Error">失败时的可读说明。</param>
/// <param name="Meta">元信息：工具名、行数、是否截断、来源、数据时间。</param>
public sealed record ToolResult(bool Ok, object? Data, string? Error, ToolMeta Meta)
{
    /// <summary>造一个成功结果。</summary>
    /// <param name="data">数据。</param>
    /// <param name="meta">元信息。</param>
    /// <returns>结果。</returns>
    public static ToolResult Success(object? data, ToolMeta meta) => new(true, data, null, meta);

    /// <summary>造一个失败结果。</summary>
    /// <param name="error">可读说明。</param>
    /// <param name="meta">元信息。</param>
    /// <returns>结果。</returns>
    public static ToolResult Failure(string error, ToolMeta meta) => new(false, null, error, meta);
}

/// <summary>工具结果的元信息。</summary>
/// <param name="Tool">工具名。</param>
/// <param name="Rows">数据行数；非列表时为 null。</param>
/// <param name="Truncated">是否因超过上限被截断。</param>
/// <param name="Source">数据来源。</param>
/// <param name="AsOf">价格快照时间。</param>
public sealed record ToolMeta(
    string Tool,
    int? Rows,
    bool Truncated,
    string? Source,
    string? AsOf);

/// <summary>AI 只读工具层：模型能看到的唯一数据入口。</summary>
/// <remarks>
/// <para>契约（照抄 v1 的设计说明，逐条都对应一类事故）：</para>
/// <list type="bullet">
/// <item><description>**只读**：不提供任何执行 SQL 的工具，handler 里不许有写操作。</description></item>
/// <item><description>**统一信封**：<c>{ok, data, error, meta}</c>，<c>as_of</c> 必带 ——
/// 模型据此能说「数据是 X 分钟前的」，而价格是会过期的。</description></item>
/// <item><description>**不抛异常**：参数错、查询失败都收敛成 <c>ok:false</c> 加可读文案。
/// 模型看到 <c>no such column</c> 无法自我纠正，看到「参数 me_min 不能大于 10」就能。</description></item>
/// <item><description>**参数先校验再进 handler**：模型给的参数是概率产物。</description></item>
/// </list>
/// </remarks>
public interface IAiToolRegistry
{
    /// <summary>OpenAI function calling 的 <c>tools</c> 数组。</summary>
    /// <returns>工具定义列表。</returns>
    /// <remarks>纯读取，无副作用。</remarks>
    IReadOnlyList<JsonObject> Schemas();

    /// <summary>白名单里的工具名。</summary>
    /// <returns>已注册的工具名。</returns>
    /// <remarks>闸门：只认注册表里的名字，模型编出来的名字一律拒绝。</remarks>
    IReadOnlyList<string> Names();

    /// <summary>按名调用工具。</summary>
    /// <param name="name">工具名。</param>
    /// <param name="arguments">模型给的参数。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>统一信封。<b>本方法不抛异常。</b></returns>
    Task<ToolResult> CallAsync(
        string name,
        IReadOnlyDictionary<string, JsonNode?>? arguments,
        CancellationToken cancellationToken = default);
}

/// <summary>提供「价格快照时间」，写进信封的 <c>as_of</c>。</summary>
/// <remarks>
/// 单独抽成接口而不是让注册表直接查库：<c>as_of</c> 取不到时应当返回 null
/// 而不是让整个工具调用失败 —— 数据时间未知，但数据本身仍然有用。
/// </remarks>
public interface IMarketSnapshotClock
{
    /// <summary>取最近一次价格快照时间。</summary>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>时间字符串；取不到时 null。</returns>
    /// <remarks>纯读取，无副作用；失败不抛。</remarks>
    Task<string?> GetAsOfAsync(CancellationToken cancellationToken = default);
}
