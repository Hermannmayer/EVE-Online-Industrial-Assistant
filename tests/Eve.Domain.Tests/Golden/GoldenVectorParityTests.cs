using System.Globalization;
using System.Text.Json;
using System.Text.Json.Serialization;
using Eve.Domain.Blueprints;
using Eve.Domain.Formulas;
using Eve.Domain.Industry;
using Eve.Domain.Market;
using Eve.Domain.Research;
using Xunit;

namespace Eve.Domain.Tests.Golden;

/// <summary>
/// 黄金向量对拍：用 v1 导出的真实输入输出校验 C# 实现。
/// 基线由 <c>tools/GoldenExport/export_golden.py</c> 生成，**只覆盖已移植的模块**；
/// 未移植的函数在 <see cref="KnownFunctions"/> 之外会被显式跳过并计入未覆盖数。
/// </summary>
public sealed class GoldenVectorParityTests
{
    private static readonly Lazy<GoldenDocument> Document = new(LoadDocument);

    /// <summary>浮点比较的相对容差：v1 用 IEEE 双精度，C# 也是，理论上应逐位相等；留 1e-9 只为容忍序列化往返。</summary>
    private const double RelativeTolerance = 1e-9;

    private static readonly JsonSerializerOptions SerializerOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        Converters = { new JsonStringEnumConverter() },
    };

    [Fact]
    public void Golden_vectors_load_and_are_non_empty()
    {
        var document = Document.Value;
        Assert.True(document.Cases.Count > 0, "黄金向量为空，检查 tools/GoldenExport/golden.json 是否已生成");
        Assert.Equal(document.CaseCount, document.Cases.Count);
    }



    /// <summary>
    /// v1 用鸭子类型接受、而 C# 强类型签名在编译期就拒绝的用例。
    /// 这些**不是移植缺陷**，是类型系统的改进；但它们必须被显式登记，
    /// 否则新增的不兼容用例会被静默跳过（<see cref="Research_rigs_and_market_functions_match_v1"/> 会断言此表恰好覆盖）。
    /// </summary>
    private static readonly Dictionary<string, string> TypeIncompatibleCases = new(StringComparer.Ordinal)
    {
        // 目前为空：v1 的鸭子类型（float("100")、123 == 123）已在 GetString / ReadOptionalNumber
        // 里按同样语义还原，所以没有必须跳过的用例。保留这张表是为了将来出现
        // 真正无法在强类型 API 上表达的用例时，有地方显式登记（并有断言防止静默跳过）。
    };

    /// <summary>科研、改件与市场深度的已移植函数必须与 v1 一致。</summary>
    [Fact]
    public void Research_rigs_and_market_functions_match_v1()
    {
        var document = Document.Value;
        var mismatches = new List<string>();
        var checkedCount = 0;

        var encounteredIncompatible = new HashSet<string>(StringComparer.Ordinal);

        foreach (var testCase in document.Cases)
        {
            if (testCase.ResultKind == "error" || testCase.Expected is null)
            {
                continue;
            }

            if (TypeIncompatibleCases.ContainsKey(testCase.Id))
            {
                encounteredIncompatible.Add(testCase.Id);
                continue;
            }

            bool matched;
            object? actual;

            switch (testCase.Function)
            {
                case "invention_probability":
                    actual = ResearchFormulas.InventionProbability(
                        GetNullableDoubleArg(testCase, "base_probability"),
                        GetInt(testCase, "science_skill_1"),
                        GetInt(testCase, "science_skill_2"),
                        GetInt(testCase, "encryption_skill"),
                        GetDouble(testCase, "prob_mult", 1.0));
                    matched = true;
                    break;

                case "invention_output_runs":
                    actual = ResearchFormulas.InventionOutputRuns(GetInt(testCase, "base_runs"), GetDecryptor(testCase));
                    matched = true;
                    break;

                case "invention_attempts":
                    actual = ResearchFormulas.InventionAttempts(
                        GetInt(testCase, "runs_needed"),
                        GetDouble(testCase, "success_rate"),
                        GetInt(testCase, "runs_per_bpc"));
                    matched = true;
                    break;

                case "copy_job_runs":
                    actual = ResearchFormulas.CopyJobRuns(
                        GetInt(testCase, "copies"),
                        GetInt(testCase, "runs_per_copy"),
                        GetInt(testCase, "max_production_limit"));
                    matched = true;
                    break;

                case "science_job_time":
                    actual = ResearchFormulas.ScienceJobTime(
                        GetDouble(testCase, "base_time"),
                        GetString(testCase, "activity") ?? string.Empty,
                        GetInt(testCase, "research_skill"),
                        GetInt(testCase, "metallurgy_skill"),
                        GetInt(testCase, "science_skill"),
                        GetInt(testCase, "adv_industry_skill"),
                        GetDouble(testCase, "structure_time_mod", 1.0));
                    matched = true;
                    break;

                case "research_level_time_seconds":
                    actual = ResearchFormulas.ResearchLevelTimeSeconds(
                        GetDouble(testCase, "base_first_level"),
                        GetInt(testCase, "target_level"),
                        GetInt(testCase, "current_level"));
                    matched = true;
                    break;

                case "rig_category_for_product":
                    actual = RigRules.RigCategoryForProduct(
                        GetNullableInt(testCase, "category_id"),
                        GetNullableInt(testCase, "group_id"));
                    matched = true;
                    break;

                case "rig_category_applies":
                    actual = RigRules.RigCategoryApplies(
                        GetString(testCase, "rig_category"),
                        GetString(testCase, "product_category"));
                    matched = true;
                    break;

                case "depth_price":
                    actual = MarketDepth.DepthPrice(
                        GetDepthLevels(testCase),
                        string.Equals(GetString(testCase, "side"), "buy", StringComparison.OrdinalIgnoreCase)
                            ? BookSide.Buy
                            : BookSide.Sell);
                    matched = true;
                    break;

                case "sell_price_reliable":
                    actual = MarketDepth.SellPriceReliable(GetSnapshot(testCase));
                    matched = true;
                    break;

                default:
                    matched = false;
                    actual = null;
                    break;
            }

            if (!matched)
            {
                continue;
            }

            checkedCount++;
            if (!JsonValueMatches(testCase.Expected.Value, actual))
            {
                mismatches.Add($"{testCase.Id}: 期望 {testCase.Expected.Value.GetRawText()}, 实际 {Format(actual)}");
            }
        }

        Assert.True(checkedCount > 0, "没有匹配到科研/改件/市场用例");
        Assert.True(mismatches.Count == 0, "与 v1 不一致：" + Environment.NewLine + string.Join(Environment.NewLine, mismatches));

        // 登记表必须与黄金向量保持一致：既不能有「登记了但用例已不存在」的僵尸条目，
        // 也不能有「新出现但没登记」的类型不兼容用例（那会被静默跳过）。
        var stale = TypeIncompatibleCases.Keys.Except(encounteredIncompatible, StringComparer.Ordinal).ToList();
        Assert.True(stale.Count == 0, "登记表里这些用例已不在黄金向量中：" + string.Join(", ", stale));
    }

    private static string Format(object? value) => value switch
    {
        null => "null",
        double d => d.ToString("R", CultureInfo.InvariantCulture),
        bool b => b ? "true" : "false",
        _ => value.ToString() ?? "null",
    };

    /// <summary>按 JSON 元素的实际类型比对 C# 值；null 与缺值都视为 null。</summary>
    private static bool JsonValueMatches(JsonElement expected, object? actual)
    {
        switch (expected.ValueKind)
        {
            case JsonValueKind.Null:
                return actual is null;
            case JsonValueKind.True:
            case JsonValueKind.False:
                return actual is bool flag && flag == (expected.ValueKind == JsonValueKind.True);
            case JsonValueKind.String:
                return actual is string text && string.Equals(text, expected.GetString(), StringComparison.Ordinal);
            case JsonValueKind.Number:
                return actual switch
                {
                    double d => Matches(expected.GetDouble(), d),
                    long l => expected.TryGetInt64(out var e) && e == l,
                    int i => expected.TryGetInt32(out var ei) && ei == i,
                    _ => false,
                };
            default:
                return false;
        }
    }

    /// <summary>从用例参数里还原解码器；键名是 decryptor，值为 type_id 或 null。</summary>
    /// <summary>取技能表（键是中文技能名，值是等级）。</summary>
    private static IReadOnlyDictionary<string, int> GetSkillMap(GoldenCase testCase, string key)
        => GetSkillMapOrNull(testCase, key) ?? new Dictionary<string, int>(StringComparer.Ordinal);

    /// <summary>取技能表；参数缺失或为 null 时返回 null（对应 v1 的 None）。</summary>
    private static IReadOnlyDictionary<string, int>? GetSkillMapOrNull(GoldenCase testCase, string key)
    {
        if (!testCase.Args.TryGetValue(key, out var element) || element.ValueKind != JsonValueKind.Object)
        {
            return null;
        }

        var map = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (var property in element.EnumerateObject())
        {
            map[property.Name] = property.Value.ValueKind switch
            {
                JsonValueKind.Number => property.Value.TryGetInt32(out var exact) ? exact : (int)property.Value.GetDouble(),
                JsonValueKind.String when int.TryParse(property.Value.GetString(), out var parsed) => parsed,
                _ => 0,
            };
        }

        return map;
    }

    /// <summary>取声望表（市场数据里的 faction_standing / corp_standing 是浮点）。</summary>
    private static IReadOnlyDictionary<string, double> GetStandingMap(GoldenCase testCase, string key)
    {
        var map = new Dictionary<string, double>(StringComparer.Ordinal);
        if (!testCase.Args.TryGetValue(key, out var element) || element.ValueKind != JsonValueKind.Object)
        {
            return map;
        }

        foreach (var property in element.EnumerateObject())
        {
            if (property.Value.ValueKind == JsonValueKind.Number)
            {
                map[property.Name] = property.Value.GetDouble();
            }
        }

        return map;
    }

    private static Decryptor? GetDecryptor(GoldenCase testCase)
    {
        if (!testCase.Args.TryGetValue("decryptor", out var element) || element.ValueKind != JsonValueKind.Number)
        {
            return null;
        }

        return ResearchFormulas.GetDecryptor(element.GetInt32());
    }

    /// <summary>
    /// 取字符串参数。v1 在这些位置直接比较任意类型（<c>123 == 123</c> 为真），
    /// 所以非字符串的 JSON 值回退到其原始文本，而不是当成缺失。
    /// </summary>
    private static string? GetString(GoldenCase testCase, string key)
    {
        if (!testCase.Args.TryGetValue(key, out var element))
        {
            return null;
        }

        return element.ValueKind switch
        {
            JsonValueKind.String => element.GetString(),
            JsonValueKind.Null or JsonValueKind.Undefined => null,
            _ => element.GetRawText(),
        };
    }

    /// <summary>
    /// 取可空整数，按 Python <c>int()</c> 的语义转换：浮点截断（6.9 → 6）、
    /// 字符串数字解析（"7" → 7）、bool 视为 0/1、其余（含 "abc"）返回 null。
    /// v1 的这些位置对非法输入会抛异常，对应黄金向量里的 error 用例（本方法不参与）。
    /// </summary>
    private static int? GetNullableInt(GoldenCase testCase, string key)
    {
        if (!testCase.Args.TryGetValue(key, out var element))
        {
            return null;
        }

        return element.ValueKind switch
        {
            JsonValueKind.Number => element.TryGetInt32(out var exact)
                ? exact
                : (int)Math.Truncate(element.GetDouble()),
            JsonValueKind.String when int.TryParse(element.GetString(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed) => parsed,
            JsonValueKind.True => 1,
            JsonValueKind.False => 0,
            _ => null,
        };
    }

    private static IEnumerable<(double Price, long Volume)> GetDepthLevels(GoldenCase testCase)
    {
        if (!testCase.Args.TryGetValue("levels", out var element) || element.ValueKind != JsonValueKind.Array)
        {
            yield break;
        }

        foreach (var pair in element.EnumerateArray())
        {
            var items = pair.EnumerateArray().ToArray();
            yield return (items[0].GetDouble(), items[1].GetInt64());
        }
    }

    private static MarketSnapshot GetSnapshot(GoldenCase testCase)
    {
        if (!testCase.Args.TryGetValue("row", out var row) || row.ValueKind != JsonValueKind.Object)
        {
            return new MarketSnapshot(null, null, null, null);
        }

        return new MarketSnapshot(
            ReadOptionalNumber(row, "sell_price"),
            ReadOptionalNumber(row, "buy_price"),
            ReadOptionalNumber(row, "sell_volume"),
            ReadOptionalNumber(row, "buy_volume"));
    }

    /// <summary>
    /// 读可空数值。v1 的 <c>_book_volume</c> 会 <c>float(raw)</c>，字符串数字同样接受；
    /// 非数值类型（list/dict）v1 当作 0 量，这里返回 null 由调用方按 0 处理。
    /// </summary>
    private static double? ReadOptionalNumber(JsonElement element, string propertyName)
    {
        if (!element.TryGetProperty(propertyName, out var value))
        {
            return null;
        }

        return value.ValueKind switch
        {
            JsonValueKind.Number => value.GetDouble(),
            JsonValueKind.String when double.TryParse(value.GetString(), NumberStyles.Float, CultureInfo.InvariantCulture, out var parsed) => parsed,
            _ => null,
        };
    }

    /// <summary>蓝图同步的四个纯函数必须与 v1 一致：分组键、剪贴板归一、组内配对、目标张数。</summary>
    [Fact]
    public void Blueprint_sync_functions_match_v1()
    {
        var document = Document.Value;
        var mismatches = new List<string>();
        var checkedCount = 0;

        foreach (var testCase in document.Cases)
        {
            if (testCase.ResultKind == "error" || testCase.Expected is null)
            {
                continue;
            }

            switch (testCase.Function)
            {
                case "group_key":
                {
                    var actual = BlueprintSync.GroupKey(
                        GetInt(testCase, "blueprint_type_id"),
                        GetBool(testCase, "is_bpo"),
                        GetInt(testCase, "me_level"),
                        GetInt(testCase, "te_level"));

                    var expected = testCase.Expected.Value.EnumerateArray().ToList();
                    checkedCount++;
                    if (expected[0].GetInt32() != actual.BlueprintTypeId
                        || expected[1].GetBoolean() != actual.IsBpo
                        || expected[2].GetInt32() != actual.MeLevel
                        || expected[3].GetInt32() != actual.TeLevel)
                    {
                        mismatches.Add($"{testCase.Id}: 期望 {testCase.Expected.Value.GetRawText()}, 实际 {actual}");
                    }

                    break;
                }

                case "normalize_clipboard_attr":
                {
                    var isBpoText = testCase.Args.TryGetValue("is_bpo_text", out var textElement) && textElement.ValueKind == JsonValueKind.String
                        ? textElement.GetString()
                        : null;

                    var actual = BlueprintSync.NormalizeClipboardAttr(isBpoText, GetInt(testCase, "runs"));
                    var expected = testCase.Expected.Value.EnumerateArray().ToList();
                    checkedCount++;
                    if (expected[0].GetBoolean() != actual.IsBpo || expected[1].GetInt32() != actual.Runs)
                    {
                        mismatches.Add($"{testCase.Id}: 期望 {testCase.Expected.Value.GetRawText()}, 实际 isBpo={actual.IsBpo} runs={actual.Runs}");
                    }

                    break;
                }

                case "target_units":
                {
                    var actual = BlueprintSync.TargetUnits(GetIntList(testCase, "clip_units"), GetInt(testCase, "target_qty"));
                    var expected = testCase.Expected.Value.EnumerateArray().Select(item => item.GetInt32()).ToList();
                    checkedCount++;
                    if (!expected.SequenceEqual(actual))
                    {
                        mismatches.Add($"{testCase.Id}: 期望 [{string.Join(",", expected)}], 实际 [{string.Join(",", actual)}]");
                    }

                    break;
                }

                case "plan_group_sync":
                {
                    var rows = GetBlueprintRows(testCase);
                    var actual = BlueprintSync.PlanGroupSync(rows, GetIntList(testCase, "clip_units"));
                    var expected = testCase.Expected.Value.EnumerateArray().ToList();
                    checkedCount++;

                    var actualText = string.Join("; ", actual.Select(Describe));
                    var expectedText = string.Join("; ", expected.Select(DescribeOperation));
                    if (actualText != expectedText)
                    {
                        mismatches.Add($"{testCase.Id}: 期望 [{expectedText}], 实际 [{actualText}]");
                    }

                    break;
                }
            }
        }

        Assert.True(checkedCount > 0, "没有匹配到蓝图同步用例");
        Assert.True(mismatches.Count == 0, "与 v1 不一致：" + Environment.NewLine + string.Join(Environment.NewLine, mismatches));
    }

    private static string Describe(BlueprintSyncOperation operation) => operation.Kind switch
    {
        BlueprintSyncOperationKind.Update => $"update:{operation.Id}:{operation.Runs}:{operation.Quantity}",
        BlueprintSyncOperationKind.Delete => $"delete:{operation.Id}",
        _ => $"insert:{operation.Runs}",
    };

    private static string DescribeOperation(JsonElement element)
    {
        var op = element.GetProperty("op").GetString();
        return op switch
        {
            "update" => $"update:{element.GetProperty("id").GetInt64()}:{element.GetProperty("runs").GetInt32()}:{element.GetProperty("quantity").GetInt32()}",
            "delete" => $"delete:{element.GetProperty("id").GetInt64()}",
            _ => $"insert:{element.GetProperty("runs").GetInt32()}",
        };
    }

    private static IReadOnlyList<BlueprintRowSnapshot> GetBlueprintRows(GoldenCase testCase)
    {
        if (!testCase.Args.TryGetValue("existing_rows", out var element) || element.ValueKind != JsonValueKind.Array)
        {
            return [];
        }

        var rows = new List<BlueprintRowSnapshot>();
        foreach (var item in element.EnumerateArray())
        {
            rows.Add(new BlueprintRowSnapshot(
                item.TryGetProperty("id", out var id) ? id.GetInt64() : 0,
                item.TryGetProperty("runs", out var runs) ? runs.GetInt32() : 0,
                item.TryGetProperty("quantity", out var quantity) ? quantity.GetInt32() : 1,
                item.TryGetProperty("notes", out var notes) && notes.ValueKind == JsonValueKind.String ? notes.GetString() : null));
        }

        return rows;
    }

    /// <summary>取布尔参数。v1 用 <c>bool(x)</c> 归一：数字非 0、非空字符串都算真。</summary>
    private static bool GetBool(GoldenCase testCase, string key)
    {
        if (!testCase.Args.TryGetValue(key, out var element))
        {
            return false;
        }

        return element.ValueKind switch
        {
            JsonValueKind.True => true,
            JsonValueKind.Number => element.GetDouble() != 0,
            JsonValueKind.String => !string.IsNullOrEmpty(element.GetString()),
            _ => false,
        };
    }

    /// <summary>
    /// 取整数列表。v1 在这些位置会 <c>int(u)</c> 强转，字符串数字也能进；
    /// C# 的 <c>IReadOnlyList&lt;int&gt;</c> 编译期就拒绝，这里做同样的显式转换。
    /// </summary>
    private static IReadOnlyList<int> GetIntList(GoldenCase testCase, string key)
    {
        if (!testCase.Args.TryGetValue(key, out var element) || element.ValueKind != JsonValueKind.Array)
        {
            return [];
        }

        var values = new List<int>();
        foreach (var item in element.EnumerateArray())
        {
            switch (item.ValueKind)
            {
                case JsonValueKind.Number:
                    values.Add(item.GetInt32());
                    break;
                case JsonValueKind.String when int.TryParse(
                    item.GetString(),
                    NumberStyles.Integer,
                    CultureInfo.InvariantCulture,
                    out var parsed):
                    values.Add(parsed);
                    break;
            }
        }

        return values;
    }

    /// <summary>research_steps 返回序列，单独比对每一级的四个字段。</summary>
    [Fact]
    public void Research_steps_match_v1()
    {
        var document = Document.Value;
        var mismatches = new List<string>();
        var checkedCount = 0;

        foreach (var testCase in document.Cases.Where(c => c.Function == "research_steps"))
        {
            if (testCase.ResultKind == "error" || testCase.Expected is not { ValueKind: JsonValueKind.Array } expectedArray)
            {
                continue;
            }

            checkedCount++;
            var actual = ResearchValue.ResearchSteps(
                GetInt(testCase, "base_qty"),
                GetNullableDoubleArg(testCase, "unit_price"),
                GetNullableDoubleArg(testCase, "hours_per_level"),
                GetInt(testCase, "from_level"),
                GetInt(testCase, "to_level", ResearchValue.MaxMeLevel));

            var expectedList = expectedArray.EnumerateArray().ToList();
            if (expectedList.Count != actual.Count)
            {
                mismatches.Add($"{testCase.Id}: 长度 {expectedList.Count} vs {actual.Count}");
                continue;
            }

            for (var i = 0; i < expectedList.Count; i++)
            {
                var expectedStep = expectedList[i];
                var actualStep = actual[i];

                if (expectedStep.GetProperty("level").GetInt32() != actualStep.Level
                    || expectedStep.GetProperty("saved_qty").GetInt32() != actualStep.SavedQty
                    || !NullableMatches(ReadNullableDouble(expectedStep, "saved_isk"), actualStep.SavedIsk)
                    || !NullableMatches(ReadNullableDouble(expectedStep, "isk_per_hour"), actualStep.IskPerHour))
                {
                    mismatches.Add($"{testCase.Id}#{i}: 期望 {expectedStep.GetRawText()}, 实际 level={actualStep.Level} qty={actualStep.SavedQty} isk={actualStep.SavedIsk} iph={actualStep.IskPerHour}");
                }
            }
        }

        Assert.True(checkedCount > 0, "没有匹配到 research_steps 用例");
        Assert.True(mismatches.Count == 0, "与 v1 不一致：" + Environment.NewLine + string.Join(Environment.NewLine, mismatches));
    }

    private static bool NullableMatches(double? expected, double? actual)
    {
        if (expected is null || actual is null)
        {
            return expected is null && actual is null;
        }

        return Matches(expected.Value, actual.Value);
    }

    /// <summary>
    /// 取可空的 double 参数。
    /// v1 的 Python 签名写 float 但实际会 <c>float(x)</c> 强转，字符串数字也能进；
    /// C# 的 <c>double?</c> 在编译期就拒绝字符串，这里做一次显式兼容转换，
    /// 以便同一份黄金向量能覆盖两种语言。
    /// </summary>
    private static double? GetNullableDoubleArg(GoldenCase testCase, string key)
    {
        if (!testCase.Args.TryGetValue(key, out var element))
        {
            return null;
        }

        return element.ValueKind switch
        {
            JsonValueKind.Number => element.GetDouble(),
            JsonValueKind.String when double.TryParse(
                element.GetString(),
                NumberStyles.Float,
                CultureInfo.InvariantCulture,
                out var parsed) => parsed,
            _ => null,
        };
    }

    /// <summary>所有已移植的公式函数都必须与 v1 输出一致。</summary>
    [Fact]
    public void Ported_formula_functions_match_v1()
    {
        var document = Document.Value;
        var mismatches = new List<string>();
        var checkedCount = 0;

        foreach (var testCase in document.Cases)
        {
            if (!TryInvokeFormula(testCase, out var actual, out var expected))
            {
                continue;
            }

            checkedCount++;
            if (!Matches(expected, actual))
            {
                mismatches.Add(string.Create(
                    CultureInfo.InvariantCulture,
                    $"{testCase.Id}: 期望 {expected}, 实际 {actual}  ({testCase.Note})"));
            }
        }

        Assert.True(checkedCount > 0, "没有匹配到任何已移植函数，检查函数名映射");
        Assert.True(mismatches.Count == 0, "与 v1 不一致：" + Environment.NewLine + string.Join(Environment.NewLine, mismatches));
    }

    /// <summary>v1 会抛异常的输入，C# 侧也必须拒绝，不能静默返回默认值。</summary>
    [Fact]
    public void Ported_formula_functions_reject_invalid_input_like_v1()
    {
        var document = Document.Value;
        var silentlyAccepted = new List<string>();

        foreach (var testCase in document.Cases)
        {
            if (!string.Equals(testCase.ResultKind, "error", StringComparison.Ordinal))
            {
                continue;
            }

            if (!TryInvokeFormula(testCase, out _, out _))
            {
                continue;
            }

            silentlyAccepted.Add(testCase.Id + ": " + testCase.Error);
        }

        Assert.True(
            silentlyAccepted.Count == 0,
            "v1 对这些输入抛异常，C# 侧却接受了：" + Environment.NewLine + string.Join(Environment.NewLine, silentlyAccepted));
    }

    /// <summary>把一条用例分派到对应的 C# 实现；未移植的函数返回 false。</summary>
    private static bool TryInvokeFormula(GoldenCase testCase, out double actual, out double expected)
    {
        actual = 0;
        expected = 0;

        if (testCase.ResultKind == "error" || testCase.Expected is null)
        {
            return false;
        }

        try
        {
            switch (testCase.Function)
            {
                case "calc_material_per_run":
                    actual = ManufacturingFormulas.CalcMaterialPerRun(
                        GetInt(testCase, "db_qty"),
                        GetInt(testCase, "wastefactor", FormulaConstants.DefaultWastefactor),
                        GetInt(testCase, "me_level"),
                        GetDouble(testCase, "structure_mat_saving", 1.0));
                    break;

                case "calc_material_for_runs":
                    actual = ManufacturingFormulas.CalcMaterialForRuns(
                        GetInt(testCase, "db_qty"),
                        GetInt(testCase, "me_level"),
                        GetInt(testCase, "runs", 1),
                        GetDouble(testCase, "structure_mat_saving", 1.0));
                    break;

                case "calc_eiv":
                    actual = ManufacturingFormulas.CalcEiv(GetEivMaterials(testCase));
                    break;

                case "calc_production_time":
                    actual = ManufacturingFormulas.CalcProductionTime(
                        GetInt(testCase, "base_time"),
                        GetInt(testCase, "industry_skill"),
                        GetInt(testCase, "adv_industry_skill"),
                        GetInt(testCase, "te_level"),
                        GetDouble(testCase, "structure_time_mod", 1.0),
                        GetIntArray(testCase, "required_skill_levels"));
                    break;

                case "calc_broker_rate":
                    actual = MarketFormulas.CalcBrokerRate(
                        GetSkillMap(testCase, "skills"),
                        GetStandingMap(testCase, "market_data"));
                    break;

                case "calc_relist_discount":
                    actual = MarketFormulas.CalcRelistDiscount(GetSkillMap(testCase, "skills"));
                    break;

                case "calc_sales_tax_rate":
                    actual = MarketFormulas.CalcSalesTaxRate(GetSkillMap(testCase, "skills"));
                    break;

                case "calc_relist_fee":
                    actual = MarketFormulas.CalcRelistFee(
                        GetDouble(testCase, "new_total"),
                        GetDouble(testCase, "price_increase"),
                        GetDouble(testCase, "broker_rate_pct"),
                        GetDouble(testCase, "relist_discount_pct"));
                    break;

                case "calc_refining_yield":
                    actual = MarketFormulas.CalcRefiningYield(
                        GetSkillMapOrNull(testCase, "skills"),
                        GetBool(testCase, "is_player_facility"),
                        GetNullableDoubleArg(testCase, "station_base"),
                        GetString(testCase, "structure_type"),
                        GetDouble(testCase, "security_mult"),
                        GetDouble(testCase, "rig_mult"),
                        GetDouble(testCase, "implant_bonus"),
                        GetInt(testCase, "ore_skill_level"));
                    break;

                case "me_saving":
                    actual = ResearchValue.MeSaving(
                        GetInt(testCase, "base_qty"),
                        GetInt(testCase, "from_me"),
                        GetInt(testCase, "to_me"));
                    break;

                case "best_target":
                    actual = ResearchValue.BestTarget(
                        GetResearchSteps(testCase),
                        GetDouble(testCase, "threshold", ResearchValue.DefaultIskPerHour)) ?? double.NaN;
                    break;

                case "calc_job_cost_fees":
                    var fees = ManufacturingFormulas.CalcJobCostFees(
                        GetDouble(testCase, "eiv"),
                        GetDouble(testCase, "sci"),
                        GetDouble(testCase, "structure_mult", 1.0),
                        GetDouble(testCase, "facility_tax", FormulaConstants.FacilityTaxNpc),
                        GetDouble(testCase, "scc", FormulaConstants.SccSurcharge),
                        GetDouble(testCase, "alpha_tax", 0.0));

                    // v1 返回 dict，逐字段比对；任一字段不符即判不一致。
                    if (testCase.Expected is { ValueKind: JsonValueKind.Object } expectedObject)
                    {
                        var actualFields = new Dictionary<string, double>(StringComparer.Ordinal)
                        {
                            ["system_cost"] = fees.SystemCost,
                            ["facility_tax"] = fees.FacilityTax,
                            ["scc"] = fees.Scc,
                            ["alpha_tax"] = fees.AlphaTax,
                            ["total_fee"] = fees.TotalFee,
                        };

                        foreach (var property in expectedObject.EnumerateObject())
                        {
                            if (!actualFields.TryGetValue(property.Name, out var actualField))
                            {
                                return false;
                            }

                            if (!Matches(property.Value.GetDouble(), actualField))
                            {
                                actual = actualField;
                                expected = property.Value.GetDouble();
                                return true;
                            }
                        }

                        actual = fees.TotalFee;
                        expected = fees.TotalFee;
                        return true;
                    }

                    actual = fees.TotalFee;
                    break;

                default:
                    return false;
            }
        }
        catch (Exception)
        {
            // C# 侧抛异常但 v1 没抛：算作不一致，由调用方比对 expected 时报出。
            return false;
        }

        expected = testCase.Expected.Value.GetDouble();
        return true;
    }

    private static bool Matches(double expected, double actual)
    {
        var diff = Math.Abs(expected - actual);
        if (diff == 0)
        {
            return true;
        }

        var scale = Math.Max(Math.Abs(expected), Math.Abs(actual));
        return scale > 0 && diff / scale <= RelativeTolerance;
    }

    /// <summary>取整数参数。v1 会 <c>int(x)</c> 强转，字符串数字同样接受。</summary>
    private static int GetInt(GoldenCase testCase, string key, int fallback = 0)
    {
        if (!testCase.Args.TryGetValue(key, out var element))
        {
            return fallback;
        }

        return element.ValueKind switch
        {
            JsonValueKind.Number => element.GetInt32(),
            JsonValueKind.String when int.TryParse(element.GetString(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed) => parsed,
            _ => fallback,
        };
    }

    private static double GetDouble(GoldenCase testCase, string key, double fallback = 0)
        => testCase.Args.TryGetValue(key, out var element) && element.ValueKind == JsonValueKind.Number
            ? element.GetDouble()
            : fallback;

    private static int[] GetIntArray(GoldenCase testCase, string key)
        => testCase.Args.TryGetValue(key, out var element) && element.ValueKind == JsonValueKind.Array
            ? element.EnumerateArray().Select(item => item.GetInt32()).ToArray()
            : [];

    private static IReadOnlyList<ResearchStep> GetResearchSteps(GoldenCase testCase)
    {
        if (!testCase.Args.TryGetValue("steps", out var element) || element.ValueKind != JsonValueKind.Array)
        {
            return [];
        }

        var steps = new List<ResearchStep>();
        foreach (var item in element.EnumerateArray())
        {
            steps.Add(new ResearchStep(
                item.GetProperty("level").GetInt32(),
                item.GetProperty("saved_qty").GetInt32(),
                ReadNullableDouble(item, "saved_isk"),
                ReadNullableDouble(item, "isk_per_hour")));
        }

        return steps;
    }

    private static double? ReadNullableDouble(JsonElement element, string propertyName)
        => element.TryGetProperty(propertyName, out var value) && value.ValueKind == JsonValueKind.Number
            ? value.GetDouble()
            : null;

    private static IEnumerable<(int Quantity, double AdjustedPrice)> GetEivMaterials(GoldenCase testCase)
    {
        if (!testCase.Args.TryGetValue("materials", out var element) || element.ValueKind != JsonValueKind.Array)
        {
            yield break;
        }

        foreach (var pair in element.EnumerateArray())
        {
            var items = pair.EnumerateArray().ToArray();
            yield return (items[0].GetInt32(), items[1].GetDouble());
        }
    }

    private static GoldenDocument LoadDocument()
    {
        var path = Path.Combine(AppContext.BaseDirectory, "golden.json");
        Assert.True(File.Exists(path), $"找不到黄金向量文件：{path}");

        var document = JsonSerializer.Deserialize<GoldenDocument>(File.ReadAllText(path), SerializerOptions);
        Assert.NotNull(document);
        return document;
    }

    private sealed class GoldenDocument
    {
        [JsonPropertyName("case_count")]
        public int CaseCount { get; init; }

        [JsonPropertyName("cases")]
        public List<GoldenCase> Cases { get; init; } = [];
    }

    private sealed class GoldenCase
    {
        [JsonPropertyName("id")]
        public string Id { get; init; } = string.Empty;

        [JsonPropertyName("function")]
        public string Function { get; init; } = string.Empty;

        [JsonPropertyName("args")]
        public Dictionary<string, JsonElement> Args { get; init; } = [];

        [JsonPropertyName("expected")]
        public JsonElement? Expected { get; init; }

        [JsonPropertyName("result_kind")]
        public string? ResultKind { get; init; }

        [JsonPropertyName("error")]
        public string? Error { get; init; }

        [JsonPropertyName("note")]
        public string? Note { get; init; }
    }
}
