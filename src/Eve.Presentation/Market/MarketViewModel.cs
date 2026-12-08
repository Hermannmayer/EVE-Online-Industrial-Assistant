using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Market;

/// <summary>市场贸易页：跨星域套利扫描。</summary>
/// <remarks>
/// <para>
/// 在 A 星域**买**（吃别人的卖单），到 B 星域**卖**（卖给别人的买单），
/// 赚两个价之间的差。方向搞反是最容易出的错，所以界面上把「从/到」写成
/// 明确的动词而不是两个星域名。
/// </para>
/// </remarks>
public sealed partial class MarketViewModel : ViewModelBase
{
    /// <summary>常用星域（吉他 / 艾玛 / 多迪克斯 / 海瑟 / 索巴色普）。</summary>
    /// <remarks>
    /// <para>
    /// 名字**一律以 <c>reference.db</c> 的 <c>region.zh_name</c> 为准**（下面这五个值是从库里查出来的）。
    /// </para>
    /// <para>
    /// **这里曾经写错过 4 个**，而且错法是特别隐蔽的一种：填进去的是
    /// 「艾玛/多迪克斯/海瑟/索巴色普」，其中「索巴色普」「辛迪加」本身是
    /// **另外两个星域的真实中文名**。用户选了它不会报错 —— 程序会老老实实
    /// 去查那个星域，返回一份格式完全正常、但根本不是他要的数据。
    /// 硬编码外部数据这种错误不会崩、不会警告，只会静默给出别人的数据，
    /// 是本项目最该避免的一类错误。
    /// </para>
    /// <para>
    /// 校验方式（改这里之前请重跑一遍）：<c>SELECT region_id, zh_name FROM region</c>。
    /// </para>
    /// </remarks>
    public static IReadOnlyList<HubOption> Hubs { get; } =
    [
        new HubOption(10000002, "吉他（伏尔戈）"),
        new HubOption(10000043, "艾玛（多美）"),
        new HubOption(10000032, "多迪克斯（金纳泽）"),
        new HubOption(10000030, "海瑟（西玛特尔）"),
        new HubOption(10000042, "赫克（美特伯里斯）"),
    ];

    private readonly IArbitrageQuery? _query;

    /// <summary>创建页面。</summary>
    /// <param name="query">套利查询。</param>
    public MarketViewModel(IArbitrageQuery? query = null)
    {
        _query = query;
        SelectedBuyHub = Hubs[0];
        SelectedSellHub = Hubs[1];
        StatusText = query is null
            ? "市场数据不可用：数据库未就绪。"
            : "选好「从哪儿买」和「到哪儿卖」，点「扫描」。";
    }

    /// <summary>买入星域。</summary>
    [ObservableProperty]
    public partial HubOption? SelectedBuyHub { get; set; }

    /// <summary>卖出星域。</summary>
    [ObservableProperty]
    public partial HubOption? SelectedSellHub { get; set; }

    /// <summary>最小毛利率（百分数）。</summary>
    [ObservableProperty]
    public partial double MinMargin { get; set; } = 10.0;

    /// <summary>状态栏。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>是否正在扫描。</summary>
    [ObservableProperty]
    public partial bool IsScanning { get; set; }

    /// <summary>套利结果。</summary>
    public ObservableCollection<ArbitrageRowViewModel> Rows { get; } = [];

    /// <summary>交换买卖方向。</summary>
    /// <remarks>纯 UI 操作，无副作用。</remarks>
    [RelayCommand]
    public void Swap()
    {
        (SelectedBuyHub, SelectedSellHub) = (SelectedSellHub, SelectedBuyHub);
        StatusText = "已交换买卖方向，记得重新扫描。";
    }

    /// <summary>扫描套利机会。</summary>
    /// <remarks>副作用：读 mkt / ref 两库（只读）。</remarks>
    [RelayCommand]
    public void Scan()
    {
        Rows.Clear();

        if (_query is null)
        {
            StatusText = "市场数据不可用：数据库未就绪。";
            return;
        }

        if (SelectedBuyHub is not { } buy || SelectedSellHub is not { } sell)
        {
            StatusText = "请先选择买入与卖出星域。";
            return;
        }

        if (buy.RegionId == sell.RegionId)
        {
            StatusText = "买入与卖出是同一个星域，没有套利空间。";
            return;
        }

        IsScanning = true;
        try
        {
            var opportunities = _query.Scan(buy.RegionId, sell.RegionId, MinMargin, 200);

            foreach (var item in opportunities)
            {
                Rows.Add(new ArbitrageRowViewModel(item));
            }

            StatusText = opportunities.Count == 0
                ? $"没有毛利率 ≥ {MinMargin:0.#}% 的机会。可以降低门槛再看。"
                : $"从{buy.Name}买、到{sell.Name}卖：{opportunities.Count} 个机会（毛利率 ≥ {MinMargin:0.#}%）";
        }
        finally
        {
            IsScanning = false;
        }
    }
}

/// <summary>一个可选星域。</summary>
/// <param name="RegionId">星域 id。</param>
/// <param name="Name">显示名。</param>
public sealed record HubOption(int RegionId, string Name);

/// <summary>套利结果的一行。</summary>
/// <remarks>
/// <para>
/// **显示值与排序值必须分开**：表格里显示的带千分位与百分号（"1,000.00"、"12.5%"），
/// 但排序必须按原始数值。
/// </para>
/// <para>
/// 这里原来只有一个字符串属性，而 DataGrid 默认按绑定值的类型排序 ——
/// 于是 「"1,000.00" &lt; "900.00"」成立，价格/利润/数量三类列**排出来是错的**。
/// 更麻烦的是它看起来「排了」，用户不会怀疑，只会觉得程序算错了。
/// v1 在 trade_rank_model.py 头部专门注释过必须按原始数值排。
/// </para>
/// <para>
/// 现在 <c>*Text</c> 供显示、数值属性供 <c>SortMemberPath</c> 排序。
/// </para>
/// </remarks>
public sealed class ArbitrageRowViewModel
{
    /// <summary>创建一行。</summary>
    /// <param name="item">查询结果。</param>
    public ArbitrageRowViewModel(ArbitrageOpportunity item)
    {
        ArgumentNullException.ThrowIfNull(item);

        Name = item.Name;

        BuyPriceValue = item.BuyPrice;
        SellPriceValue = item.SellPrice;
        ProfitPerUnitValue = item.ProfitPerUnit;
        MarginValue = item.MarginPercent;
        VolumeValue = item.Volume;
        ProfitTotalValue = item.ProfitTotal;

        BuyPrice = item.BuyPrice.ToString("N2", CultureInfo.CurrentCulture);
        SellPrice = item.SellPrice.ToString("N2", CultureInfo.CurrentCulture);
        ProfitPerUnit = item.ProfitPerUnit.ToString("N2", CultureInfo.CurrentCulture);
        Margin = item.MarginPercent.ToString("0.#", CultureInfo.CurrentCulture) + "%";
        Volume = item.Volume.ToString("N0", CultureInfo.CurrentCulture);
        ProfitTotal = item.ProfitTotal.ToString("N0", CultureInfo.CurrentCulture);
    }

    /// <summary>买入价的原始数值（排序用）。</summary>
    public double BuyPriceValue { get; }

    /// <summary>卖出价的原始数值（排序用）。</summary>
    public double SellPriceValue { get; }

    /// <summary>每件毛利的原始数值（排序用）。</summary>
    public double ProfitPerUnitValue { get; }

    /// <summary>毛利率的原始数值（排序用）。</summary>
    public double MarginValue { get; }

    /// <summary>可交易量的原始数值（排序用）。</summary>
    public long VolumeValue { get; }

    /// <summary>总毛利的原始数值（排序用）。</summary>
    public double ProfitTotalValue { get; }

    /// <summary>物品名。</summary>
    public string Name { get; }

    /// <summary>买入价。</summary>
    public string BuyPrice { get; }

    /// <summary>卖出价。</summary>
    public string SellPrice { get; }

    /// <summary>每件毛利。</summary>
    public string ProfitPerUnit { get; }

    /// <summary>毛利率。</summary>
    public string Margin { get; }

    /// <summary>可交易量。</summary>
    public string Volume { get; }

    /// <summary>总毛利。</summary>
    public string ProfitTotal { get; }
}
