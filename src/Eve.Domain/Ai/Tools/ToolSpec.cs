using System.Globalization;
using System.Text.Json.Nodes;

namespace Eve.Domain.Ai.Tools;

/// <summary>参数不合法（类型错 / 越界 / 枚举外 / 缺必填）。</summary>
public sealed class ToolArgumentException : Exception
{
    /// <summary>创建异常。</summary>
    /// <param name="message">给模型看的说明。</param>
    public ToolArgumentException(string message) : base(message) { }
}

/// <summary>一个只读工具的规格。</summary>
/// <param name="Name">工具名，形如 <c>inventory.summary</c>。</param>
/// <param name="Description">给模型看的用途说明。</param>
/// <param name="Parameters">JSON Schema 形式的参数定义。</param>
/// <param name="Handler">执行体。</param>
/// <param name="MaxRows">返回列表时的最大行数。</param>
/// <param name="Sources">数据来源，写进信封供模型说明依据。</param>
public sealed record ToolSpec(
    string Name,
    string Description,
    JsonObject Parameters,
    Func<IReadOnlyDictionary<string, object?>, object?> Handler,
    int MaxRows,
    IReadOnlyList<string> Sources)
{
    /// <summary>默认最大行数。</summary>
    public const int DefaultMaxRows = 200;
}

/// <summary>参数校验：把模型给的 JSON 值按 schema 收敛成本地类型。</summary>
/// <remarks>
/// <para>
/// **为什么要在进 handler 之前校验**：模型给的参数是概率产物，可能少字段、类型错、
/// 给个不存在的枚举值。让这些进到 SQL 层会变成「no such column」之类的错误，
/// 模型看不懂，也就无法自我纠正。
/// </para>
/// <para>纯函数，无副作用。</para>
/// </remarks>
public static class ToolArguments
{
    /// <summary>按 schema 校验并转换一组参数。</summary>
    /// <param name="spec">工具规格。</param>
    /// <param name="raw">模型给的原值。</param>
    /// <returns>转换后的参数。</returns>
    /// <exception cref="ToolArgumentException">参数不合法。</exception>
    /// <remarks>纯函数，无副作用。</remarks>
    public static IReadOnlyDictionary<string, object?> Validate(
        ToolSpec spec,
        IReadOnlyDictionary<string, JsonNode?>? raw)
    {
        ArgumentNullException.ThrowIfNull(spec);

        var properties = spec.Parameters["properties"] as JsonObject ?? [];
        var cleaned = new Dictionary<string, object?>(StringComparer.Ordinal);

        foreach (var (key, value) in raw ?? new Dictionary<string, JsonNode?>())
        {
            if (properties[key] is not JsonObject schema)
            {
                // 不认识的参数直接拒绝：静默忽略会让模型以为自己传对了，
                // 然后困惑于「为什么结果不对」。
                throw new ToolArgumentException($"不认识的参数：{key}");
            }

            cleaned[key] = Coerce(key, value, schema);
        }

        if (spec.Parameters["required"] is JsonArray required)
        {
            foreach (var node in required)
            {
                var key = node?.GetValue<string>();
                if (key is not null && !cleaned.ContainsKey(key))
                {
                    throw new ToolArgumentException($"缺少必填参数：{key}");
                }
            }
        }

        return cleaned;
    }

    /// <summary>把单个值按 schema 转换。</summary>
    private static object? Coerce(string name, JsonNode? value, JsonObject schema)
    {
        var kind = schema["type"]?.GetValue<string>();

        object? result = kind switch
        {
            "integer" => ToInteger(name, value),
            "number" => ToNumber(name, value),
            "boolean" => ToBoolean(value),
            "array" => ToArray(name, value, schema["items"] as JsonObject),
            _ => value?.ToString() ?? string.Empty,
        };

        // 枚举与范围：模型给错值时要明确告诉它可选范围，它才知道怎么改。
        // **大小写敏感**：枚举值会直接进 SQL 的 WHERE，静默接受大小写变体会让
        //「activity 传 Manufacturing 时查出空结果」变成一个查不出的谜。
        if (schema["enum"] is JsonArray allowed && result is not null)
        {
            var options = allowed.Select(node => node?.ToString() ?? string.Empty).ToList();
            if (!options.Contains(result.ToString() ?? string.Empty, StringComparer.Ordinal))
            {
                throw new ToolArgumentException($"参数 {name} 只能是 {string.Join(" / ", options)}");
            }
        }

        if (result is double or long or int)
        {
            var numeric = Convert.ToDouble(result, CultureInfo.InvariantCulture);
            if (schema["minimum"] is JsonNode min
                && numeric < Convert.ToDouble(min.ToString(), CultureInfo.InvariantCulture))
            {
                throw new ToolArgumentException($"参数 {name} 不能小于 {min}");
            }

            if (schema["maximum"] is JsonNode max
                && numeric > Convert.ToDouble(max.ToString(), CultureInfo.InvariantCulture))
            {
                throw new ToolArgumentException($"参数 {name} 不能大于 {max}");
            }
        }

        return result;
    }

    private static long ToInteger(string name, JsonNode? value)
    {
        if (value is null)
        {
            throw new ToolArgumentException($"参数 {name} 应该是整数");
        }

        // **不能用 GetValue<double>()**：JsonValue 会记住它的原始类型，
        // 一个从 int 建出来的节点用 GetValue<double>() 会抛 InvalidOperationException。
        // 模型的 JSON 里 6 与 6.0 都合法，两者都必须接受。
        try
        {
            return value.GetValueKind() switch
            {
                System.Text.Json.JsonValueKind.Number => TryNumeric(value, name),
                System.Text.Json.JsonValueKind.String => (long)double.Parse(
                    value.GetValue<string>(), CultureInfo.InvariantCulture),
                _ => throw new ToolArgumentException($"参数 {name} 应该是整数"),
            };
        }
        catch (FormatException)
        {
            throw new ToolArgumentException($"参数 {name} 应该是整数");
        }
        catch (InvalidOperationException)
        {
            throw new ToolArgumentException($"参数 {name} 应该是整数");
        }
        catch (OverflowException)
        {
            throw new ToolArgumentException($"参数 {name} 超出可表示范围");
        }
    }

    /// <summary>把一个 JSON 数字节点转成整数，不依赖它内部的原始类型。</summary>
    /// <param name="value">数字节点。</param>
    /// <param name="name">参数名，用于错误文案。</param>
    /// <returns>整数部分。</returns>
    /// <remarks>
    /// 依次试 int / long / double / decimal：模型给的 JSON 数字可能是任意宽度，
    /// 死盯一种类型必然漏掉。纯函数，无副作用。
    /// </remarks>
    private static long TryNumeric(JsonNode node, string name)
    {
        // TryGetValue 定义在 JsonValue 上，JsonNode 没有 —— 先转下来再试。
        if (node is not JsonValue value)
        {
            throw new ToolArgumentException($"参数 {name} 应该是整数");
        }

        if (value.TryGetValue<int>(out var intValue))
        {
            return intValue;
        }

        if (value.TryGetValue<long>(out var longValue))
        {
            return longValue;
        }

        if (value.TryGetValue<double>(out var doubleValue))
        {
            return (long)doubleValue;
        }

        if (value.TryGetValue<decimal>(out var decimalValue))
        {
            return (long)decimalValue;
        }

        throw new ToolArgumentException($"参数 {name} 应该是整数");
    }

    private static double ToNumber(string name, JsonNode? value)
    {
        if (value is null)
        {
            throw new ToolArgumentException($"参数 {name} 应该是数字");
        }

        try
        {
            return value.GetValueKind() == System.Text.Json.JsonValueKind.Number
                ? TryNumeric(value, name)
                : double.Parse(value.GetValue<string>(), CultureInfo.InvariantCulture);
        }
        catch (FormatException)
        {
            throw new ToolArgumentException($"参数 {name} 应该是数字");
        }
        catch (InvalidOperationException)
        {
            throw new ToolArgumentException($"参数 {name} 应该是数字");
        }
    }

    private static bool ToBoolean(JsonNode? value)
    {
        try
        {
            return value?.GetValueKind() switch
            {
                System.Text.Json.JsonValueKind.True => true,
                System.Text.Json.JsonValueKind.False => false,
                System.Text.Json.JsonValueKind.Number => value.GetValue<double>() != 0,
                System.Text.Json.JsonValueKind.String => bool.Parse(value.GetValue<string>()),
                _ => false,
            };
        }
        catch (FormatException)
        {
            return false;
        }
    }

    private static IReadOnlyList<object?> ToArray(string name, JsonNode? value, JsonObject? itemSchema)
    {
        if (value is not JsonArray array)
        {
            throw new ToolArgumentException($"参数 {name} 应该是数组");
        }

        var items = new List<object?>(array.Count);
        foreach (var node in array)
        {
            items.Add(itemSchema is null ? node?.ToString() : Coerce(name + "[]", node, itemSchema));
        }

        return items;
    }
}
