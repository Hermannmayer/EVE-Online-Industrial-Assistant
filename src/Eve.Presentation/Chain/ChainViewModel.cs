using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Chain;

/// <summary>成本传导链页：某个产物的配方逐级展开，看每级材料的成本占比与「未跟涨度」。</summary>
/// <remarks>
/// <para>
/// **未跟涨度是这页唯一不可替代的产出**。只看涨跌回答不了「现在做还来不来得及」：
/// 真正要问的是「我买这些料的时候，它们涨了没有」。这个数把父项涨幅按成本占比
/// 分摊到各子项再相减 —— 正值说明原料还没跟上成品的涨势（现在做还有利润），
/// 负值说明原料涨得比成品还凶（利润正在被挤）。
/// </para>
/// <para>
/// **缺值一律显示「—」而不是 0**：0 会被读成「没涨」，而实际是「没有历史行情」。
/// 这正是查询层缺值返回 null 而不是 0 的原因，界面必须原样守住这条口径。
/// </para>
/// </remarks>
public sealed partial class ChainViewModel : ViewModelBase
{
    /// <summary>取价星域：吉他（伏尔戈）。</summary>
    /// <remarks>
    /// 与查询层默认值一致。做成常量而不是界面可选项：换星域会让占比整体变化，
    /// 而用户看的是「配方结构是否已经传导到成本」，不是跨星域比价。
    /// </remarks>
    private const int JitaRegionId = 10000002;

    private readonly IMarketChainQuery? _query;

    /// <summary>创建页面。</summary>
    /// <param name="query">传导链查询。</param>
    public ChainViewModel(IMarketChainQuery? query = null)
    {
        _query = query;
        StatusText = query is null
            ? "传导链不可用：数据库未就绪。"
            : "输入产物类型 id（例如 179 是三钛合金），选层数，点「展开」。";
    }

    /// <summary>根产物类型 id。</summary>
    /// <remarks>
    /// 与 <c>NumericUpDown.Value</c> 同为 <see cref="decimal"/>：编译绑定要求两端类型一致，
    /// 换成 double 会静默绑定失败 —— 输入框看似能打字，点「展开」时读到的却永远是默认值。
    /// </remarks>
    [ObservableProperty]
    public partial decimal ProductId { get; set; } = 179;

    /// <summary>展开层数（1–4）。</summary>
    [ObservableProperty]
    public partial decimal Depth { get; set; } = 2;

    /// <summary>状态栏。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>未跟涨度的图例说明。</summary>
    /// <remarks>
    /// 这个指标名字自解释程度很低，不写清「谁减谁」用户就只能看数字瞎猜。
    /// 措辞里刻意带上「本行所属的父项」，因为同一行在不同父项下未跟涨度是不同的。
    /// </remarks>
    public static string ResidualLegend =>
        "未跟涨度 = 本行所属父项的 30 天涨幅 − 该父项材料按成本占比加权的 30 天涨幅。"
        + "正值：原料还没跟上成品的涨势，现在做利润还在；负值：原料涨得比成品凶，利润正被挤压。";

    /// <summary>传导链行。</summary>
    public ObservableCollection<ChainRowViewModel> Rows { get; } = [];

    /// <summary>展开传导链。</summary>
    /// <remarks>副作用：读 mkt / ref / bp 三库（只读）。</remarks>
    [RelayCommand]
    public void Expand()
    {
        Rows.Clear();

        if (_query is null)
        {
            StatusText = "传导链不可用：数据库未就绪。";
            return;
        }

        // id 是正整数：负数或 0 在 ref 库里不存在，直接给出「请填什么」而不是让它查空。
        if (ProductId <= 0)
        {
            StatusText = "产物 id 必须是正整数（例如 179 是三钛合金）。";
            return;
        }

        if (ProductId > int.MaxValue)
        {
            StatusText = "产物 id 超出范围。EVE 的类型 id 都是正整数，通常不超过 7 位数。";
            return;
        }

        var depth = (int)Depth;
        var rows = _query.Build((int)ProductId, depth, JitaRegionId);

        if (rows.Count == 0)
        {
            // 空结果要区分是「没有配方」还是「id 写错了」—— 两者都能得到空集合，
            // 但用户接下来该做的事完全不同。
            StatusText = $"产物 {ProductId:0} 没有可展开的制造/反应配方（id 写错，或它是基础矿物这类本来就没有配方的物品）。";
            return;
        }

        foreach (var row in rows)
        {
            Rows.Add(new ChainRowViewModel(row));
        }

        var residual = rows.Count(row => row.NotCaughtUp is not null);
        var missingPrice = rows.Count(row => row.Price is null);

        StatusText = $"产物 {ProductId:0}：{rows.Count} 行材料，{depth} 层"
            + (missingPrice > 0 ? $"；{missingPrice} 行无行情（单价显示「—」）" : string.Empty)
            + (residual == 0 ? "；历史行情不足，算不出未跟涨度" : $"，{residual} 行能算未跟涨度");
    }
}

/// <summary>传导链的一行。</summary>
/// <remarks>
/// 所有数值都先在构造时转成字符串：DataGrid 的列直接绑字符串，
/// 格式化口径只在这一个地方决定，不会出现「单价两位小数、占比四位小数」这种不一致。
/// </remarks>
public sealed class ChainRowViewModel
{
    /// <summary>缺值占位符。</summary>
    private const string Missing = "—";

    /// <summary>创建一行。</summary>
    /// <param name="row">查询结果。</param>
    public ChainRowViewModel(MarketChainRow row)
    {
        Level = row.Level.ToString("0", CultureInfo.CurrentCulture);
        Name = row.Name;
        Quantity = FormatQuantity(row.Quantity);
        Price = FormatPrice(row.Price);
        CostShare = FormatSharePercent(row.CostShare);

        // 涨跌一律带正负号：满屏百分比里，不带号的正数看不出是涨还是没动。
        Change30 = FormatPercent(row.Change30, signed: true);
        Change90 = FormatPercent(row.Change90, signed: true);
        Change180 = FormatPercent(row.Change180, signed: true);
        NotCaughtUp = FormatPercent(row.NotCaughtUp, signed: true);
        Occurs = row.Occurs.ToString("0", CultureInfo.CurrentCulture);

        // 排序用原始数值（上面的 *Text 是格式化字符串，DataGrid 绑它们会按字典序排）。
        LevelValue = row.Level;
        QuantityValue = row.Quantity ?? double.MinValue;
        PriceValue = row.Price ?? double.MinValue;
        CostShareValue = row.CostShare ?? double.MinValue;
        Change30Value = row.Change30 ?? double.MinValue;
        Change90Value = row.Change90 ?? double.MinValue;
        Change180Value = row.Change180 ?? double.MinValue;
        NotCaughtUpValue = row.NotCaughtUp ?? double.MinValue;
        OccursValue = row.Occurs;
    }

    /// <summary>层级。</summary>
    public string Level { get; }

    /// <summary>材料名。</summary>
    public string Name { get; }

    /// <summary>用量（原始用量，未含 ME 损耗）。</summary>
    public string Quantity { get; }

    /// <summary>单价。</summary>
    public string Price { get; }

    /// <summary>在父项材料成本里的占比。</summary>
    public string CostShare { get; }

    /// <summary>30 天涨跌。</summary>
    public string Change30 { get; }

    /// <summary>90 天涨跌。</summary>
    public string Change90 { get; }

    /// <summary>180 天涨跌。</summary>
    public string Change180 { get; }

    /// <summary>未跟涨度。</summary>
    public string NotCaughtUp { get; }

    /// <summary>在整棵树里出现几次。</summary>
    public string Occurs { get; }

    // ── 排序用数值属性 ────────────────────────────────────────
    // 缺失值用 double.MinValue 让「—」沉到最底，不与真实的 0 混排。

    /// <summary>层级的排序值。</summary>
    public int LevelValue { get; }

    /// <summary>用量的排序值。</summary>
    public double QuantityValue { get; }

    /// <summary>单价的排序值。</summary>
    public double PriceValue { get; }

    /// <summary>成本占比的排序值（0–1 比例）。</summary>
    public double CostShareValue { get; }

    /// <summary>30 天涨跌的排序值。</summary>
    public double Change30Value { get; }

    /// <summary>90 天涨跌的排序值。</summary>
    public double Change90Value { get; }

    /// <summary>180 天涨跌的排序值。</summary>
    public double Change180Value { get; }

    /// <summary>未跟涨度的排序值。</summary>
    public double NotCaughtUpValue { get; }

    /// <summary>出现次数的排序值。</summary>
    public int OccursValue { get; }

    /// <summary>用量：配方用量不带小数点。</summary>
    private static string FormatQuantity(double? value)
        => value is { } quantity
            ? quantity.ToString("N0", CultureInfo.CurrentCulture)
            : Missing;

    /// <summary>单价：ISK 两位小数。</summary>
    /// <remarks>价格可以是小数（低单价矿），也可能很大，用千分位分组便于阅读。</remarks>
    private static string FormatPrice(double? value)
        => value is { } price
            ? price.ToString("N2", CultureInfo.CurrentCulture)
            : Missing;

    /// <summary>成本占比：查询层给的是 0–1 的比例，这里乘 100 显示成百分数。</summary>
    /// <param name="value">比例（0.3821 表示 38.21%）。</param>
    /// <remarks>
    /// **占比与涨跌的量纲不同**：占比是 0–1 的比例，涨跌已经是百分数。
    /// 两者共用一次「乘 100」会让其中一边系统性差 100 倍 —— 这是最容易漏看的口径错。
    /// </remarks>
    private static string FormatSharePercent(double? value)
        => value is { } share
            ? (share * 100).ToString("0.00", CultureInfo.CurrentCulture) + "%"
            : Missing;

    /// <summary>百分比：统一两位小数。</summary>
    /// <param name="value">百分比数值（12.34 表示 12.34%）。</param>
    /// <param name="signed">是否强制显示正号（未跟涨度需要，涨跌本身就带符号也会显示）。</param>
    private static string FormatPercent(double? value, bool signed = false)
        => value is { } number
            ? number.ToString(signed ? "+0.00;-0.00;0.00" : "0.00", CultureInfo.CurrentCulture) + "%"
            : Missing;
}
