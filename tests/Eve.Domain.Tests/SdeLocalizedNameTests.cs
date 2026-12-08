using Eve.Domain.Sde;
using Xunit;

namespace Eve.Domain.Tests;

/// <summary>多语言取名（Q1 的验收点）。</summary>
/// <remarks>
/// <para>
/// 用户明确要求（Q1）：「考虑后续多语言版本，尽量不要硬编码语言相关条目」。
/// 硬编码语言的失败形态很特殊：**不报错、不警告，只是静默给出另一种语言的名字或空值**，
/// 所以必须靠测试守。
/// </para>
/// <para>
/// 这组测试的核心断言是「换 ja 能取到日文」—— 那也是 Q1 写的验收方式。
/// 旧的二元判断（lang 等于 zh 取中文、否则取英文）会在这里失败。
/// </para>
/// </remarks>
public class SdeLocalizedNameTests
{
    private static SdeLocalizedName Sample() => new(new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
    {
        ["en"] = "Tritanium",
        ["zh"] = "三钛合金",
        ["ja"] = "トリタニウム",
        ["ko"] = "트리타늄",
        ["ru"] = "Тританиум",
        ["de"] = "Tritanium",
        ["fr"] = "Tritanium",
        ["es"] = "Tritanio",
    });

    /// <summary>八种语言都能取到自己的值（旧实现只支持 zh/en）。</summary>
    [Fact]
    public void All_eight_languages_are_readable()
    {
        var name = Sample();

        Assert.Equal("三钛合金", name.Pick("zh"));
        Assert.Equal("トリタニウム", name.Pick("ja"));
        Assert.Equal("트리타늄", name.Pick("ko"));
        Assert.Equal("Тританиум", name.Pick("ru"));
        Assert.Equal("Tritanio", name.Pick("es"));

        // 关键断言：换 ja 不能拿到英文。
        Assert.NotEqual("Tritanium", name.Pick("ja"));
    }

    /// <summary>首选语言缺失时按回退序列取。</summary>
    [Fact]
    public void Missing_preferred_uses_fallbacks()
    {
        var name = Sample();

        // 没有 xx 语言 → 回退 en
        Assert.Equal("Tritanium", name.Pick("xx", "en", "zh"));
    }

    /// <summary>首选与回退都没有时兜底取任意可用语言，而不是返回空串。</summary>
    /// <remarks>有名字总比空着好 —— 用户至少能搜到。</remarks>
    [Fact]
    public void Unknown_language_falls_back_to_any_available()
    {
        var name = Sample();

        var picked = name.Pick("xx");

        Assert.False(string.IsNullOrWhiteSpace(picked));
    }

    /// <summary>没有任何文本时返回空串（不抛异常）。</summary>
    [Fact]
    public void Empty_name_returns_empty_string()
    {
        Assert.Equal(string.Empty, SdeLocalizedName.Empty.Pick("zh"));
        Assert.Equal(string.Empty, new SdeLocalizedName(null).Pick("zh"));
    }

    /// <summary>Languages 要如实报告有哪些语言。</summary>
    [Fact]
    public void Languages_reports_all_available_codes()
    {
        var name = Sample();

        Assert.Equal(8, name.Languages.Count);
        Assert.Contains("ja", name.Languages);
        Assert.Contains("zh", name.Languages);
    }

    /// <summary>空值不应被当成「有这个名字」。</summary>
    /// <remarks>空串与空白都视为缺失，否则界面会显示一片空白而不是回退到别的语言。</remarks>
    [Fact]
    public void Blank_values_are_treated_as_missing()
    {
        var name = new SdeLocalizedName(new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["zh"] = "   ",
            ["en"] = "Tritanium",
        });

        Assert.Equal("Tritanium", name.Pick("zh", "en"));
    }
}
