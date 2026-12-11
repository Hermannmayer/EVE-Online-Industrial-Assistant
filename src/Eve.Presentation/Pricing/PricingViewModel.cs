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
    private readonly Eve.Application.Refining.IRefineYieldQuery? _yields;

    /// <summary>创建页面。</summary>
    /// <param name="query">估价查询。</param>
    /// <param name="yields">精炼产率来源（角色技能 + 建筑）；null 时产率只能手填。</param>
    public PricingViewModel(
        INameAppraisalQuery? query = null,
        Eve.Application.Refining.IRefineYieldQuery? yields = null)
    {
        _query = query;
        _yields = yields;
        LoadYieldSources();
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
    public partial decimal DiscountPercent { get; set; } = 100m;

    /// <summary>可选角色名。</summary>
    public System.Collections.ObjectModel.ObservableCollection<string> Characters { get; } = [];

    /// <summary>可选机库名（精炼场地）。</summary>
    public System.Collections.ObjectModel.ObservableCollection<string> Hangars { get; } = [];

    /// <summary>已加载的机库 id，与 <see cref="Hangars"/> 一一对应。</summary>
    private readonly List<long> _hangarIds = [];

    /// <summary>选中的角色；null 表示不按技能加成。</summary>
    [ObservableProperty]
    public partial string? SelectedCharacter { get; set; }

    /// <summary>选中的精炼场地机库。</summary>
    [ObservableProperty]
    public partial string? SelectedHangar { get; set; }

    /// <summary>产率来源说明（NPC 站 / 玩家建筑 / 该建筑不支持精炼）。</summary>
    [ObservableProperty]
    public partial string RefineYieldSource { get; set; } = string.Empty;

    /// <summary>加载角色与机库列表（各自留一个「不选」项）。</summary>
    private void LoadYieldSources()
    {
        if (_yields is null)
        {
            return;
        }

        try
        {
            foreach (var name in _yields.Characters())
            {
                Characters.Add(name);
            }

            foreach (var (id, name) in _yields.Hangars())
            {
                _hangarIds.Add(id);
                Hangars.Add(name);
            }
        }
        catch (InvalidOperationException)
        {
            // 列表读不到时下拉留空，产率仍可手填。
        }

        RecalculateYield();
    }

    /// <summary>按当前角色与场地重算产率，写回产率输入框。</summary>
    /// <remarks>
    /// 产率写回输入框而不是另存一份：界面只有一个真值来源，
    /// 用户手改后也不会与下拉显示的数字打架。
    /// </remarks>
    [RelayCommand]
    public void RecalculateYield()
    {
        if (_yields is null)
        {
            RefineYieldSource = "产率需手动填写（角色/建筑数据不可用）";
            return;
        }

        long? hangarId = null;
        var index = Hangars.IndexOf(SelectedHangar ?? string.Empty);
        if (index >= 0 && index < _hangarIds.Count)
        {
            hangarId = _hangarIds[index];
        }

        try
        {
            var rate = _yields.Compute(SelectedCharacter, hangarId);
            RefineYieldPercent = Math.Round(rate.Yield * 100, 2);
            RefineYieldSource = rate.Source;
        }
        catch (InvalidOperationException)
        {
            RefineYieldSource = "产率计算失败（数据库错误），请手动填写";
        }
    }

    partial void OnSelectedCharacterChanged(string? value) => RecalculateYield();

    partial void OnSelectedHangarChanged(string? value) => RecalculateYield();

    /// <summary>当前选中的行（数量翻倍用）。</summary>
    [ObservableProperty]
    public partial AppraisalLineViewModel? SelectedRow { get; set; }

    /// <summary>把选中行的数量乘 2。</summary>
    /// <remarks>纯本地重算：单价还是同一份行情，只改数量，不必重新查库。</remarks>
    [RelayCommand]
    public void DoubleSelectedQuantity() => ScaleSelected(2);

    /// <summary>把选中行的数量乘 10。</summary>
    [RelayCommand]
    public void TenTimesSelectedQuantity() => ScaleSelected(10);

    /// <summary>按系数改选中行的数量，并刷新受影响的汇总。</summary>
    /// <param name="factor">倍数。</param>
    private void ScaleSelected(int factor)
    {
        if (SelectedRow is null)
        {
            StatusText = "先选中一行再改数量。";
            return;
        }

        SelectedRow.Scale(factor);
        RecomputeTotalsFromRows();
    }

    /// <summary>由当前各行重算三个金额汇总（数量改动后调用）。</summary>
    /// <remarks>
    /// 只重算金额，不动行本身 —— 行的小计已经自己按新数量算好了。
    /// 这里再乘一次就会重复计数。
    /// </remarks>
    private void RecomputeTotalsFromRows()
    {
        var sell = Rows.Where(r => r.TotalValue > double.MinValue).Sum(r => r.TotalValue);
        var buy = Rows.Where(r => r.BuyTotalValue > double.MinValue).Sum(r => r.BuyTotalValue);
        var volume = Rows.Sum(r => r.VolumeValue);

        var keep = (double)DiscountPercent;
        TotalText = Eve.Domain.Pricing.AppraisalMath.ApplyDiscount(sell, keep)
            .ToString("N0", System.Globalization.CultureInfo.CurrentCulture) + " ISK";
        BuyTotalText = Eve.Domain.Pricing.AppraisalMath.ApplyDiscount(buy, keep)
            .ToString("N0", System.Globalization.CultureInfo.CurrentCulture) + " ISK";
        VolumeText = volume.ToString("N1", System.Globalization.CultureInfo.CurrentCulture) + " m³";
    }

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
        var keep = (double)DiscountPercent;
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
            (double)DiscountPercent);

        if (result.UnreliableCount > 0)
        {
            StatusText += $"；其中 {result.UnreliableCount} 种卖价不可信（挂单太少），合计 "
                + result.UnreliableTotal.ToString("N0", System.Globalization.CultureInfo.CurrentCulture)
                + " ISK";
        }
    }

    /// <summary>折扣率变化后重算 —— 汇总与导出都吃这个值。</summary>
    partial void OnDiscountPercentChanged(decimal value)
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
/// <remarks>
/// 数量可改：估价页要在不重新查库的前提下做「数量翻倍」。
/// 单价不动、数量变，小计按行重算 —— 只要单价还是同一份行情，这样算就是准的。
/// </remarks>
public sealed partial class AppraisalLineViewModel : ViewModelBase
{
    /// <summary>卖单单价原值（用于重算）。</summary>
    private readonly double? _sellUnit;

    /// <summary>买单单价原值（用于重算）。</summary>
    private readonly double? _buyUnit;

    /// <summary>单位体积（m³/件）。</summary>
    private readonly double _unitVolume;

    /// <summary>创建一行。</summary>
    /// <param name="line">查询结果。</param>
    public AppraisalLineViewModel(AppraisalLine line)
    {
        ArgumentNullException.ThrowIfNull(line);
        TypeId = line.TypeId ?? 0;
        Name = line.Name;
        Reliability = line.Reliable switch
        {
            true => "可信",
            false => "不可信",
            null => "无数据",
        };

        _sellUnit = line.UnitPrice;
        _buyUnit = line.BuyUnitPrice;
        _unitVolume = line.Volume is { } totalVolume && line.Quantity > 0
            ? totalVolume / line.Quantity
            : 0;

        Count = line.Quantity;
        RefineTotal = line.RefineTotal is { } rt
            ? rt.ToString("N0", System.Globalization.CultureInfo.CurrentCulture)
            : "—";
        RefineTotalValue = line.RefineTotal ?? double.MinValue;

        Refresh();
    }

    /// <summary>物品 TypeId（用于图标列）。</summary>
    public int TypeId { get; }

    /// <summary>物品名。</summary>
    public string Name { get; }

    /// <summary>当前数量（可改）。</summary>
    [ObservableProperty]
    public partial long Count { get; set; }

    /// <summary>卖价可信度三态。</summary>
    public string Reliability { get; }

    /// <summary>精炼价值（显示）。</summary>
    public string RefineTotal { get; }

    /// <summary>精炼价值（排序用）。</summary>
    public double RefineTotalValue { get; }

    /// <summary>数量（显示，已格式化）。</summary>
    public string Quantity => Count.ToString("N0", System.Globalization.CultureInfo.CurrentCulture);

    /// <summary>体积（显示）。</summary>
    public string Volume => (_unitVolume * Count).ToString("N1", System.Globalization.CultureInfo.CurrentCulture);

    /// <summary>买单单价（显示）。</summary>
    public string BuyUnitPrice => _buyUnit is { } bu
        ? bu.ToString("N2", System.Globalization.CultureInfo.CurrentCulture)
        : "—";

    /// <summary>卖单单价（显示）。</summary>
    public string UnitPrice => _sellUnit is { } su
        ? su.ToString("N2", System.Globalization.CultureInfo.CurrentCulture)
        : "—";

    /// <summary>买单小计（显示）。</summary>
    public string BuyTotal => _buyUnit is { } bu
        ? (bu * Count).ToString("N0", System.Globalization.CultureInfo.CurrentCulture)
        : "—";

    /// <summary>卖单小计（显示）。</summary>
    public string TotalLine => _sellUnit is { } su
        ? (su * Count).ToString("N0", System.Globalization.CultureInfo.CurrentCulture)
        : "—";

    // ── 排序用数值属性 ────────────────────────────────────────
    // 显示用字符串会被 DataGrid 按字典序排（"9,000" < "10,000" 反过来）。
    // 缺失值用 double.MinValue 让「无数据」沉底，而不是与「真的 0」混在一起。

    /// <summary>数量（排序用）。</summary>
    public long QuantityValue => Count;

    /// <summary>单价（排序用）。</summary>
    public double UnitPriceValue => _sellUnit ?? double.MinValue;

    /// <summary>小计（排序用）。</summary>
    public double TotalValue => _sellUnit is { } su ? su * Count : double.MinValue;

    /// <summary>买单小计（排序用）。</summary>
    public double BuyTotalValue => _buyUnit is { } bu ? bu * Count : double.MinValue;

    /// <summary>体积（排序用）。</summary>
    public double VolumeValue => _unitVolume * Count;

    /// <summary>数量乘以一个系数。</summary>
    /// <param name="factor">2 或 10 之类的整数倍。</param>
    public void Scale(int factor)
    {
        if (factor <= 0)
        {
            return;
        }

        Count = Math.Min(Count * factor, long.MaxValue / factor);
    }

    /// <summary>数量变化后把所有派生列的通知一次性发出去。</summary>
    partial void OnCountChanged(long value) => Refresh();

    private void Refresh()
    {
        OnPropertyChanged(nameof(Quantity));
        OnPropertyChanged(nameof(Volume));
        OnPropertyChanged(nameof(TotalLine));
        OnPropertyChanged(nameof(BuyTotal));
        OnPropertyChanged(nameof(QuantityValue));
        OnPropertyChanged(nameof(TotalValue));
        OnPropertyChanged(nameof(BuyTotalValue));
        OnPropertyChanged(nameof(VolumeValue));
    }
}
