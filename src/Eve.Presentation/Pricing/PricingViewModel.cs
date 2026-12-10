using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;
using Eve.Domain.Text;

namespace Eve.Presentation.Pricing;

/// <summary>估价页：粘贴物品列表 → 按卖价估价，三态显示可信度。</summary>
/// <remarks>
/// <para>
/// v1 的核心入口之一。用户从游戏里 Ctrl+C 复制物品列表（制表符分隔的名字与数量），
/// 粘进来就能看到总价值 —— 这是「我这个值多少钱」这个问题的直接答案。
/// </para>
/// <para>
/// **未匹配的物品要显式列出**，不能悄悄丢掉：用户粘贴 20 种、只有 18 种匹配时，
/// 如果只说总额，他会以为少的那两种不值钱。
/// </para>
/// </remarks>
public sealed partial class PricingViewModel : ViewModelBase
{
    private const int JitaRegionId = 10000002;

    private readonly INameAppraisalQuery? _query;

    /// <summary>创建页面。</summary>
    /// <param name="query">估价查询。</param>
    public PricingViewModel(INameAppraisalQuery? query = null)
    {
        _query = query;
        StatusText = query is null
            ? "估价不可用：数据库未就绪。"
            : "从游戏里复制物品列表（Ctrl+C），粘贴到上方文本框，然后点「估价」。";
    }

    /// <summary>粘贴进来的原始文本。</summary>
    [ObservableProperty]
    public partial string ClipboardText { get; set; } = string.Empty;

    /// <summary>状态栏。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>总金额。</summary>
    [ObservableProperty]
    public partial string TotalText { get; set; } = "—";

    /// <summary>买价合计（立刻出货能拿到的钱）。</summary>
    /// <remarks>与卖价合计并列：两者的差就是「挂单等成交」值多少钱。</remarks>
    [ObservableProperty]
    public partial string BuyTotalText { get; set; } = "—";

    /// <summary>总体积。</summary>
    [ObservableProperty]
    public partial string VolumeText { get; set; } = "—";

    /// <summary>精炼后合计。</summary>
    [ObservableProperty]
    public partial string RefineTotalText { get; set; } = "—";

    /// <summary>估值保留百分比（100 = 不打折）。</summary>
    /// <remarks>
    /// 是「保留多少」不是「扣掉多少」：95 表示按市价 95% 估值。
    /// 交易里口语也是这个方向（「这批按九五折估」）。
    /// </remarks>
    [ObservableProperty]
    public partial double DiscountPercent { get; set; } = 100;

    /// <summary>剪贴板文本：按当前折扣导出的「名字 TAB 单价」列表。</summary>
    /// <remarks>由视图读取后写入系统剪贴板 —— Presentation 层不能引用 Avalonia。</remarks>
    [ObservableProperty]
    public partial string PriceClipboardText { get; set; } = string.Empty;

    /// <summary>精炼产出率（百分比），默认 NPC 空间站基础值。</summary>
    /// <remarks>
    /// 默认用领域层的 <c>ReprocessingStationBase</c> 而不是写 50：
    /// 那个常量将来若调整，这里跟着走，不会悄悄失配。
    /// 角色技能与建筑改装件的下拉是后续项，先给可调输入。
    /// </remarks>
    [ObservableProperty]
    public partial double RefineYieldPercent { get; set; } = Eve.Domain.Formulas.MarketFormulas.ReprocessingStationBase * 100;

    /// <summary>估价结果行。</summary>
    public ObservableCollection<AppraisalLineViewModel> Rows { get; } = [];

    /// <summary>执行估价。</summary>
    /// <remarks>副作用：读 ref / mkt 两库（只读）。</remarks>
    [RelayCommand]
    public void Appraise()
    {
        Rows.Clear();

        if (_query is null)
        {
            StatusText = "估价不可用：数据库未就绪。";
            return;
        }

        if (string.IsNullOrWhiteSpace(ClipboardText))
        {
            StatusText = "请先粘贴物品列表。";
            TotalText = "—";
            return;
        }

        var parsed = ClipboardItemListParser.Parse(ClipboardText);

        if (!parsed.Recognized || parsed.Items.Count == 0)
        {
            // 解析失败要明确说清「这个格式我认不出」，而不是给一个 0 元的结果 ——
            // 后者会让用户以为东西不值钱。
            StatusText = "认不出这个格式。请从游戏里复制物品列表（名字与数量之间是制表符）。";
            TotalText = "—";
            return;
        }

        var result = _query.Appraise(
            parsed.Items.Select(item => (item.Name, item.Quantity)),
            JitaRegionId,
            new AppraisalOptions(RefineYield: Math.Clamp(RefineYieldPercent, 0, 100) / 100.0));

        foreach (var line in result.Lines)
        {
            Rows.Add(new AppraisalLineViewModel(line));
        }

        // 折扣只作用在金额上，不作用在体积/数量/精炼产物数上 ——
        // 那些是物理量，打折不会让矿石变小。
        var keep = DiscountPercent;
        TotalText = Eve.Domain.Pricing.AppraisalMath.ApplyDiscount(result.Total, keep)
            .ToString("N0", System.Globalization.CultureInfo.CurrentCulture) + " ISK";
        BuyTotalText = Eve.Domain.Pricing.AppraisalMath.ApplyDiscount(result.BuyTotal, keep)
            .ToString("N0", System.Globalization.CultureInfo.CurrentCulture) + " ISK";
        VolumeText = result.Volume.ToString("N1", System.Globalization.CultureInfo.CurrentCulture) + " m³";
        RefineTotalText = result.RefineTotal > 0
            ? result.RefineTotal.ToString("N0", System.Globalization.CultureInfo.CurrentCulture) + " ISK"
            : "—";

        // 界面不渲染 Markdown，所以不能用 ** 强调 —— 会原样显示星号。
        // 用「↳」这类可读符号替代，重点靠措辞而不是标记。
        StatusText = result.Unmatched > 0
            ? $"共 {result.Lines.Count} 种：匹配 {result.Matched}，{result.Unmatched} 种没匹配到（见上表「无数据」行）"
            : $"共 {result.Lines.Count} 种，全部匹配";

        PriceClipboardText = Eve.Domain.Pricing.AppraisalMath.FormatPriceList(
            result.Lines.Select(line => (line.Name, line.Quantity, line.UnitPrice)),
            DiscountPercent);

        if (result.UnreliableCount > 0)
        {
            StatusText += $"；其中 {result.UnreliableCount} 种卖价不可信（挂单太少），合计 "
                + result.UnreliableTotal.ToString("N0", System.Globalization.CultureInfo.CurrentCulture)
                + " ISK";
        }
    }

    /// <summary>折扣率变化后重算 —— 汇总与导出都吃这个值。</summary>
    partial void OnDiscountPercentChanged(double value)
    {
        if (Rows.Count > 0)
        {
            Appraise();
        }
    }

    /// <summary>清空。</summary>
    /// <remarks>纯 UI 操作，无副作用。</remarks>
    [RelayCommand]
    public void Clear()
    {
        ClipboardText = string.Empty;
        Rows.Clear();
        TotalText = "—";
        BuyTotalText = "—";
        VolumeText = "—";
        RefineTotalText = "—";
        PriceClipboardText = string.Empty;
        StatusText = "已清空。";
    }
}

/// <summary>估价结果的一行。</summary>
public sealed class AppraisalLineViewModel
{
    /// <summary>创建一行。</summary>
    /// <param name="line">查询结果。</param>
    public AppraisalLineViewModel(AppraisalLine line)
    {
        Name = line.Name;
        Quantity = line.Quantity.ToString("N0", System.Globalization.CultureInfo.CurrentCulture);

        // 缺值一律显示「—」而不是 0：0 会让人以为这东西不值钱，
        // 而实际是「没有行情数据」。
        UnitPrice = line.UnitPrice is { } unit
            ? unit.ToString("N2", System.Globalization.CultureInfo.CurrentCulture)
            : "—";
        Total = line.Total is { } total
            ? total.ToString("N0", System.Globalization.CultureInfo.CurrentCulture)
            : "—";
        Reliability = line.Reliable switch
        {
            true => "可信",
            false => "不可信",
            null => "无数据",
        };

        BuyUnitPrice = line.BuyUnitPrice is { } bu
            ? bu.ToString("N2", System.Globalization.CultureInfo.CurrentCulture)
            : "—";
        BuyTotal = line.BuyTotal is { } bt
            ? bt.ToString("N0", System.Globalization.CultureInfo.CurrentCulture)
            : "—";
        // 体积为 0 多半是真没体积（蓝图之类），查不到也是 0；
        // 这里不区分，因为「一船装不装得下」用的是同一个 0。
        Volume = (line.Volume ?? 0).ToString("N1", System.Globalization.CultureInfo.CurrentCulture);
        // 不可精炼显示「—」：0 会被读成「这些矿一文不值」。
        RefineTotal = line.RefineTotal is { } rt
            ? rt.ToString("N0", System.Globalization.CultureInfo.CurrentCulture)
            : "—";

        QuantityValue = line.Quantity;
        UnitPriceValue = line.UnitPrice ?? double.MinValue;
        TotalValue = line.Total ?? double.MinValue;
        BuyTotalValue = line.BuyTotal ?? double.MinValue;
        VolumeValue = line.Volume ?? 0;
        RefineTotalValue = line.RefineTotal ?? double.MinValue;
    }

    /// <summary>物品名。</summary>
    public string Name { get; }

    /// <summary>数量（已格式化）。</summary>
    public string Quantity { get; }

    /// <summary>单价（已格式化）。</summary>
    public string UnitPrice { get; }

    /// <summary>小计（已格式化）。</summary>
    public string Total { get; }

    /// <summary>卖价可信度三态。</summary>
    public string Reliability { get; }

    /// <summary>买单单价（立刻卖掉的成交价）。</summary>
    public string BuyUnitPrice { get; }

    /// <summary>买单小计。</summary>
    public string BuyTotal { get; }

    /// <summary>体积（m³，已乘数量）。</summary>
    public string Volume { get; }

    /// <summary>按当前产率精炼后的产出总价。</summary>
    public string RefineTotal { get; }

    // ── 排序用数值属性 ────────────────────────────────────────
    // 上面那些是格式化后的字符串，供显示；DataGrid 若直接绑它们会按字典序排
    // （"9,000" < "10,000" 反过来）。这三列语义上是数字，必须用数值属性排序。
    //
    // 缺失值用 double.MinValue 让「无数据」沉底，而不是与「真的 0」混在一起。

    /// <summary>数量（排序用）。</summary>
    public long QuantityValue { get; init; }

    /// <summary>单价（排序用）。</summary>
    public double UnitPriceValue { get; init; }

    /// <summary>小计（排序用）。</summary>
    public double TotalValue { get; init; }

    /// <summary>买单小计（排序用）。</summary>
    public double BuyTotalValue { get; init; }

    /// <summary>体积（排序用）。</summary>
    public double VolumeValue { get; init; }

    /// <summary>精炼价值（排序用）。</summary>
    public double RefineTotalValue { get; init; }
}
