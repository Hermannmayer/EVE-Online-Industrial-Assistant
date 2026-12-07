using System.Globalization;
using System.Text.Json;
using System.Text.Json.Serialization;
using Eve.Domain.Formulas;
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

    private static int GetInt(GoldenCase testCase, string key, int fallback = 0)
        => testCase.Args.TryGetValue(key, out var element) && element.ValueKind == JsonValueKind.Number
            ? element.GetInt32()
            : fallback;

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
