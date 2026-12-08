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
    public static IReadOnlyList<HubOption> Hubs { get; } =
    [
        new HubOption(10000002, "吉他（伏尔戈）"),
        new HubOption(10000043, "艾玛（多明尼恩）"),
        new HubOption(10000032, "多迪克斯（辛迪加）"),
        new HubOption(10000030, "海瑟（海瑟）"),
        new HubOption(10000028, "索巴色普（索巴色普）"),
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
public sealed class ArbitrageRowViewModel
{
    /// <summary>创建一行。</summary>
    /// <param name="item">查询结果。</param>
    public ArbitrageRowViewModel(ArbitrageOpportunity item)
    {
        Name = item.Name;
        BuyPrice = item.BuyPrice.ToString("N2", CultureInfo.CurrentCulture);
        SellPrice = item.SellPrice.ToString("N2", CultureInfo.CurrentCulture);
        ProfitPerUnit = item.ProfitPerUnit.ToString("N2", CultureInfo.CurrentCulture);
        Margin = item.MarginPercent.ToString("0.#", CultureInfo.CurrentCulture) + "%";
        Volume = item.Volume.ToString("N0", CultureInfo.CurrentCulture);
        ProfitTotal = item.ProfitTotal.ToString("N0", CultureInfo.CurrentCulture);
    }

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
