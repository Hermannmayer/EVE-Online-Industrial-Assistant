using System.Text.Json.Nodes;
using Eve.Application.Ai.Tools;
using Eve.Domain.Ai.Tools;

namespace Eve.Infrastructure.Ai.Tools;

/// <summary>工具注册表：白名单、校验、信封都在这里收口。</summary>
/// <remarks>
/// 具体工具由 <see cref="IAiToolSource"/> 提供，注册表只负责调度与兜底。
/// 这样加一个工具不需要动调度逻辑，也不会有人顺手在里面写「执行任意 SQL」。
/// </remarks>
public sealed class AiToolRegistry : IAiToolRegistry
{
    private readonly IReadOnlyDictionary<string, ToolSpec> _specs;
    private readonly IMarketSnapshotClock _clock;

    /// <summary>创建注册表。</summary>
    /// <param name="sources">工具来源。</param>
    /// <param name="clock">价格快照时钟。</param>
    public AiToolRegistry(IEnumerable<IAiToolSource> sources, IMarketSnapshotClock clock)
    {
        ArgumentNullException.ThrowIfNull(sources);
        ArgumentNullException.ThrowIfNull(clock);
        _clock = clock;

        var specs = new Dictionary<string, ToolSpec>(StringComparer.Ordinal);
        foreach (var source in sources)
        {
            foreach (var spec in source.Specs)
            {
                // 重名直接抛：两个工具同名时静默覆盖，会让「为什么这个工具返回旧的」永远查不出来。
                if (!specs.TryAdd(spec.Name, spec))
                {
                    throw new InvalidOperationException($"AI 工具重名：{spec.Name}");
                }
            }
        }

        _specs = specs;
    }

    /// <inheritdoc />
    public IReadOnlyList<string> Names() => _specs.Keys.ToList();

    /// <inheritdoc />
    public IReadOnlyList<JsonObject> Schemas()
        => _specs.Values
            .Select(spec => new JsonObject
            {
                ["type"] = "function",
                ["function"] = new JsonObject
                {
                    ["name"] = spec.Name,
                    ["description"] = spec.Description,
                    ["parameters"] = spec.Parameters.DeepClone(),
                },
            })
            .ToList();

    /// <inheritdoc />
    public async Task<ToolResult> CallAsync(
        string name,
        IReadOnlyDictionary<string, JsonNode?>? arguments,
        CancellationToken cancellationToken = default)
    {
        var requested = name ?? string.Empty;
        if (!_specs.TryGetValue(requested, out var spec))
        {
            return ToolResult.Failure($"没有这个工具：{requested}", new ToolMeta(requested, null, false, null, null));
        }

        object? data;
        try
        {
            var cleaned = ToolArguments.Validate(spec, arguments);
            data = spec.Handler(cleaned);
        }
        catch (ToolArgumentException ex)
        {
            return ToolResult.Failure(ex.Message, new ToolMeta(requested, null, false, null, null));
        }
        catch (Microsoft.Data.Sqlite.SqliteException)
        {
            // **SQL 细节不外泄给模型**：它看到 no such column 无法自我纠正，
            // 反而可能据此编出一套「这表没这列」的解释去误导用户。
            return ToolResult.Failure(
                $"{requested} 查询失败（数据库错误）",
                new ToolMeta(requested, null, false, null, null));
        }
        catch (InvalidOperationException)
        {
            return ToolResult.Failure(
                $"{requested} 查询失败（当前数据不可用）",
                new ToolMeta(requested, null, false, null, null));
        }

        var rows = data is System.Collections.ICollection collection ? collection.Count : (int?)null;
        var truncated = false;
        if (data is System.Collections.IList list && list.Count > spec.MaxRows)
        {
            var kept = new List<object?>(spec.MaxRows);
            for (var i = 0; i < spec.MaxRows; i++)
            {
                kept.Add(list[i]);
            }

            data = kept;
            truncated = true;
            rows = spec.MaxRows;
        }

        var asOf = await _clock.GetAsOfAsync(cancellationToken).ConfigureAwait(false);

        return ToolResult.Success(data, new ToolMeta(
            spec.Name,
            rows,
            truncated,
            string.Join(", ", spec.Sources),
            asOf));
    }
}

/// <summary>一组工具的来源。</summary>
/// <remarks>按功能域拆文件（库存、蓝图、市场、计划），一个来源不碰另一个来源的表。</remarks>
public interface IAiToolSource
{
    /// <summary>本来源提供的工具。</summary>
    IReadOnlyList<ToolSpec> Specs { get; }
}
