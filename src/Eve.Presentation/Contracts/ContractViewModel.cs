using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Market;
using Eve.Application.Queries;
using Eve.Domain.Contracts;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Contracts;

/// <summary>合同列表的一行。</summary>
/// <param name="source">数据源。</param>
public sealed class ContractRowViewModel(ContractRow source) : ViewModelBase
{
    /// <summary>合同 id。</summary>
    public long ContractId => source.ContractId;

    /// <summary>标题（为空时用 id 兜底，避免整列空白）。</summary>
    public string Title => string.IsNullOrWhiteSpace(source.Title)
        ? $"合同 {source.ContractId}"
        : source.Title;

    /// <summary>合同类型文案。</summary>
    public string TypeText => source.Type switch
    {
        "item_exchange" => "物品交换",
        "auction" => "拍卖",
        "courier" => "运输",
        _ => source.Type ?? "—",
    };

    /// <summary>起点星系名（仅运输合同）。</summary>
    public string StartSystemText => source.StartSystemName ?? "—";

    /// <summary>终点星系名（仅运输合同）。</summary>
    public string EndSystemText => source.EndSystemName ?? "—";

    /// <summary>运输跳数。</summary>
    /// <remarks>
    /// 「—」而不是 0：起终点是玩家建筑时映射不到星系，跳数未知。
    /// 显示 0 会被读成「同星系、不用飞」。
    /// </remarks>
    public string JumpsText => source.Jumps is null
        ? "—"
        : source.Jumps.Value.ToString(CultureInfo.InvariantCulture);

    /// <summary>运输报酬。</summary>
    public string RewardText => source.Type == "courier"
        ? (source.Reward ?? 0).ToString("N0", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>运输押金。</summary>
    /// <remarks>押金远高于报酬是常态，用户要一眼看出自己压多少进去。</remarks>
    public string CollateralText => source.Type == "courier"
        ? (source.Collateral ?? 0).ToString("N0", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>每跳收益。</summary>
    /// <remarks>这是运输合同之间唯一可比的指标 —— 总报酬高的往往也远得多。</remarks>
    public string RewardPerJumpText => source.RewardPerJump is null
        ? "—"
        : source.RewardPerJump.Value.ToString("N0", CultureInfo.InvariantCulture);
    /// <summary>标价。</summary>
    public string PriceText => source.Price.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>内容物市价。</summary>
    /// <remarks>没有物品时显示「—」而不是 0 —— 0 会被读成「这份合同一文不值」。</remarks>
    public string MarketValueText => source.PricedItems > 0
        ? source.MarketValue.ToString("N0", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>价差。</summary>
    public string DiffText => source.Diff is null
        ? "—"
        : source.Diff.Value.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>价差百分比。</summary>
    public string DiffPercentText => source.DiffPercent is null
        ? "—"
        : source.DiffPercent.Value.ToString("+0.0;-0.0;0.0", CultureInfo.InvariantCulture) + "%";

    /// <summary>可信度。</summary>
    /// <remarks>
    /// 「未拉取」必须与「无物品」分开显示：前者是我们还没去取数据，后者是合同真的空。
    /// 混成一个词会让用户以为这份合同没内容，而实际上只是没查过。
    /// </remarks>
    public string StatusText => !source.ItemsFetched
        ? "未拉取"
        : ContractAnalysis.StatusText(source.Status);

    /// <summary>缺价种数（有缺价时才显示数字）。</summary>
    public string MissingText => source.MissingItems > 0
        ? source.MissingItems.ToString(CultureInfo.InvariantCulture)
        : "—";

    /// <summary>体积。</summary>
    public string VolumeText => source.Volume > 0
        ? source.Volume.ToString("N0", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>到期时间。</summary>
    public string ExpiredText => string.IsNullOrWhiteSpace(source.DateExpired) ? "—" : source.DateExpired;

    /// <summary>发布者（双击复制）。</summary>
    public string IssuerText => $"发布者 #{source.ContractId}";

    /// <summary>地点描述。</summary>
    public string LocationText => source.StartSystemName ?? "—";

    /// <summary>当前出价文本。</summary>
    public string CurrentBidText => source.Type == "auction" ? PriceText : "—";

    /// <summary>含蓝图标记。</summary>
    public string BlueprintFlagText => source.PricedItems > 0 ? "含物品" : "—";

    /// <summary>4 态跳数文本（未计算 / 未知地点 / 需穿低安 / N 跳）。</summary>
    public string FourStateJumpText => source.Jumps switch
    {
        null when string.IsNullOrWhiteSpace(source.StartSystemName) || string.IsNullOrWhiteSpace(source.EndSystemName) => "未知地点",
        null => "未计算",
        < 0 => "需穿低安",
        var j => $"{j.Value} 跳",
    };

    /// <summary>排序键：标价。</summary>
    public double PriceValue => source.Price;

    /// <summary>排序键：市价。</summary>
    public double MarketValueNum => source.PricedItems > 0 ? source.MarketValue : double.MinValue;

    /// <summary>排序键：价差。</summary>
    public double DiffValue => source.Diff ?? double.MinValue;

    /// <summary>排序键：价差%。</summary>
    public double DiffPercentValue => source.DiffPercent ?? double.MinValue;

    /// <summary>排序键：跳数。</summary>
    public int JumpsValue => source.Jumps ?? int.MaxValue;

    /// <summary>排序键：每跳收益。</summary>
    public double RewardPerJumpValue => source.RewardPerJump ?? double.MinValue;
}

/// <summary>One item inside a contract's 13-column detail breakdown.</summary>
public sealed record ContractDetailItemRow(
    int TypeId,
    string Name,
    string Category,
    long Quantity,
    string UnitPriceText,
    string TotalPriceText,
    string VolumeText,
    string IsIncludedText,
    string IsBlueprintCopyText,
    string MeText,
    string TeText,
    string RunsText,
    string NoteText);

/// <summary>星域候选项。</summary>
public sealed record ContractRegionOption(int RegionId, string EnName, string ZhName)
{
    public string DisplayText => RegionId == 0 ? ZhName : $"{ZhName} ({EnName})";
}

/// <summary>合同市场页（v1 七个主导航里的最后一个）。</summary>
public sealed partial class ContractViewModel : ViewModelBase, Eve.Presentation.Shell.IPageLifecycle, IDisposable
{
    public string? UpdateStatusBar() => "合同市场 · 拍卖 / 交换 / 运输";

    public Task OnShownAsync(CancellationToken ct = default)
    {
        EnsureLoaded();
        return Task.CompletedTask;
    }
    private readonly IContractQuery? _query;
    private readonly IContractItemsFiller? _itemsFiller;
    private readonly ISystemJumpRouter? _jumpRouter;
    private readonly IContractRefreshService? _refreshService;
    private CancellationTokenSource? _activeCts;

    /// <summary>创建页面。</summary>
    public ContractViewModel(
        IContractQuery? query,
        IContractItemsFiller? itemsFiller = null,
        ISystemJumpRouter? jumpRouter = null,
        IContractRefreshService? refreshService = null)
    {
        _query = query;
        _itemsFiller = itemsFiller;
        _jumpRouter = jumpRouter;
        _refreshService = refreshService;
        StatusText = query is null ? "数据库不可用：请检查数据目录下的 market.db" : "就绪";
        ActiveColumns = AuctionColumns;
        SelectedRegionPreset = RegionPresets[0];
        ContextMenu =
        [
            new("复制发布者", CopySelectedIssuerCommand),
            new("复制合同标题", CopySelectedTitleCommand),
            new("补齐物品明细", FillItemsCommand),
        ];
    }

    /// <summary>合同列表右键菜单。</summary>
    public IReadOnlyList<EveContextMenuItem> ContextMenu { get; }

    [RelayCommand]
    private void CopySelectedIssuer()
    {
        if (SelectedRow is null)
        {
            return;
        }

        StatusText = $"发布者：{SelectedRow.IssuerText}";
    }

    [RelayCommand]
    private void CopySelectedTitle()
    {
        if (SelectedRow is null)
        {
            return;
        }

        StatusText = $"合同标题：{SelectedRow.Title}";
    }

    /// <summary>0 = 拍卖 (10列), 1 = 物品交换 (12列), 2 = 运输 (10列).</summary>
    [ObservableProperty]
    public partial int ActiveTabIndex { get; set; }

    /// <summary>Whether 拍卖 tab is active.</summary>
    public bool IsAuctionTab => ActiveTabIndex == 0;

    /// <summary>Whether 物品交换 tab is active.</summary>
    public bool IsExchangeTab => ActiveTabIndex == 1;

    /// <summary>Whether 运输 tab is active.</summary>
    public bool IsCourierTab => ActiveTabIndex == 2;

    /// <summary>Bottom 13-column detail panel is hidden on the 运输 tab.</summary>
    public bool ShowDetailPanel => !IsCourierTab;

    /// <summary>Selected contract row.</summary>
    [ObservableProperty]
    public partial ContractRowViewModel? SelectedRow { get; set; }

    /// <summary>Issuer search text.</summary>
    [ObservableProperty]
    public partial string IssuerSearchText { get; set; } = string.Empty;

    /// <summary>Only show blueprint contracts on the exchange tab.</summary>
    [ObservableProperty]
    public partial bool OnlyBlueprintContracts { get; set; }

    /// <summary>Jump routing mode choices for courier tab.</summary>
    public IReadOnlyList<string> JumpModes { get; } = ["高安安全路", "最短路", "低安最短", "自定义"];

    /// <summary>Selected jump routing mode.</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsCustomSecurityMode))]
    public partial string SelectedJumpMode { get; set; } = "高安安全路";

    /// <summary>Only enabled when "自定义" jump mode is selected.</summary>
    public bool IsCustomSecurityMode => string.Equals(SelectedJumpMode, "自定义", StringComparison.Ordinal);

    /// <summary>Minimum security threshold when custom routing is selected.</summary>
    [ObservableProperty]
    public partial decimal MinSecurityThreshold { get; set; } = 0.5m;

    /// <summary>预设星域列表。</summary>
    public IReadOnlyList<ContractRegionOption> RegionPresets { get; } =
    [
        new(0, "All Hubs", "全部枢纽"),
        new(10000002, "The Forge", "吉他 · 伏尔戈"),
        new(10000043, "Domain", "艾玛 · 域外"),
        new(10000032, "Sinq Laison", "多迪谢 · 辛克莱森"),
        new(10000030, "Heimatar", "伦斯 · 海玛特尔"),
        new(10000042, "Metropolis", "赫克 · 美特罗波利斯"),
    ];

    [ObservableProperty]
    public partial ContractRegionOption? SelectedRegionPreset { get; set; }

    [ObservableProperty]
    public partial string RegionSearchText { get; set; } = string.Empty;

    public ObservableCollection<ContractRegionOption> RegionSuggestions { get; } = [];

    [ObservableProperty]
    public partial bool IsRegionSuggestOpen { get; set; }

    [ObservableProperty]
    public partial string CurrentRegionLabel { get; set; } = "全部枢纽";

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasAuctionCount))]
    public partial int AuctionCount { get; set; }

    public bool HasAuctionCount => AuctionCount > 0;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasExchangeCount))]
    public partial int ExchangeCount { get; set; }

    public bool HasExchangeCount => ExchangeCount > 0;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasCourierCount))]
    public partial int CourierCount { get; set; }

    public bool HasCourierCount => CourierCount > 0;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsBusy))]
    [NotifyPropertyChangedFor(nameof(IsNotBusy))]
    public partial bool IsFetching { get; set; }

    public bool IsBusy => IsFetching || IsFilling;

    public bool IsNotBusy => !IsBusy;

    partial void OnSelectedRegionPresetChanged(ContractRegionOption? value)
    {
        if (value is not null)
        {
            CurrentRegionLabel = value.DisplayText;
        }
    }

    partial void OnRegionSearchTextChanged(string value)
    {
        RegionSuggestions.Clear();
        var q = value?.Trim() ?? string.Empty;
        if (q.Length == 0)
        {
            IsRegionSuggestOpen = false;
            return;
        }

        foreach (var opt in RegionPresets)
        {
            if (opt.ZhName.Contains(q, StringComparison.OrdinalIgnoreCase)
                || opt.EnName.Contains(q, StringComparison.OrdinalIgnoreCase))
            {
                RegionSuggestions.Add(opt);
            }
        }

        IsRegionSuggestOpen = RegionSuggestions.Count > 0;
    }

    [RelayCommand]
    private void SelectRegion(ContractRegionOption? option)
    {
        if (option is null)
        {
            return;
        }

        SelectedRegionPreset = option;
        RegionSearchText = option.DisplayText;
        IsRegionSuggestOpen = false;
    }

    /// <summary>Active columns for the selected tab.</summary>
    [ObservableProperty]
    public partial IReadOnlyList<EveGridColumnSpec> ActiveColumns { get; set; }

    /// <summary>13-column detail items for the selected contract.</summary>
    public ObservableCollection<ContractDetailItemRow> DetailItems { get; } = [];

    /// <summary>拍卖 Tab 10 列。</summary>
    public IReadOnlyList<EveGridColumnSpec> AuctionColumns { get; } =
    [
        new("Title", "物品 / 标题", nameof(ContractRowViewModel.Title), nameof(ContractRowViewModel.Title), 180, EveColumnWidthMode.Star),
        new("Issuer", "发布者", nameof(ContractRowViewModel.IssuerText), nameof(ContractRowViewModel.IssuerText), 120, EveColumnWidthMode.Pixel),
        new("Buyout", "一口价", nameof(ContractRowViewModel.PriceText), nameof(ContractRowViewModel.PriceValue), 115, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Bid", "当前出价", nameof(ContractRowViewModel.CurrentBidText), nameof(ContractRowViewModel.PriceValue), 115, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("MarketValue", "内容物市价", nameof(ContractRowViewModel.MarketValueText), nameof(ContractRowViewModel.MarketValueNum), 120, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Diff", "价差", nameof(ContractRowViewModel.DiffText), nameof(ContractRowViewModel.DiffValue), 110, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("DiffPct", "价差%", nameof(ContractRowViewModel.DiffPercentText), nameof(ContractRowViewModel.DiffPercentValue), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Status", "状态", nameof(ContractRowViewModel.StatusText), nameof(ContractRowViewModel.StatusText), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Expired", "剩余", nameof(ContractRowViewModel.ExpiredText), nameof(ContractRowViewModel.ExpiredText), 100, EveColumnWidthMode.Pixel),
        new("Location", "地点", nameof(ContractRowViewModel.LocationText), nameof(ContractRowViewModel.LocationText), 140, EveColumnWidthMode.Pixel),
    ];

    /// <summary>物品交换 Tab 12 列。</summary>
    public IReadOnlyList<EveGridColumnSpec> ExchangeColumns { get; } =
    [
        new("Title", "物品 / 标题", nameof(ContractRowViewModel.Title), nameof(ContractRowViewModel.Title), 180, EveColumnWidthMode.Star),
        new("Type", "类型", nameof(ContractRowViewModel.TypeText), nameof(ContractRowViewModel.TypeText), 80, EveColumnWidthMode.Pixel),
        new("Issuer", "发布者", nameof(ContractRowViewModel.IssuerText), nameof(ContractRowViewModel.IssuerText), 110, EveColumnWidthMode.Pixel),
        new("Price", "一口价", nameof(ContractRowViewModel.PriceText), nameof(ContractRowViewModel.PriceValue), 115, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("MarketValue", "内容物市价", nameof(ContractRowViewModel.MarketValueText), nameof(ContractRowViewModel.MarketValueNum), 120, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Diff", "价差", nameof(ContractRowViewModel.DiffText), nameof(ContractRowViewModel.DiffValue), 110, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("DiffPct", "价差%", nameof(ContractRowViewModel.DiffPercentText), nameof(ContractRowViewModel.DiffPercentValue), 80, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Missing", "缺价", nameof(ContractRowViewModel.MissingText), nameof(ContractRowViewModel.MissingText), 60, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Blueprint", "蓝图", nameof(ContractRowViewModel.BlueprintFlagText), nameof(ContractRowViewModel.BlueprintFlagText), 70, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Volume", "体积 m³", nameof(ContractRowViewModel.VolumeText), nameof(ContractRowViewModel.VolumeText), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
        new("Expired", "剩余", nameof(ContractRowViewModel.ExpiredText), nameof(ContractRowViewModel.ExpiredText), 95, EveColumnWidthMode.Pixel),
        new("Location", "地点", nameof(ContractRowViewModel.LocationText), nameof(ContractRowViewModel.LocationText), 140, EveColumnWidthMode.Pixel),
    ];

    /// <summary>运输 Tab 10 列。</summary>
    public IReadOnlyList<EveGridColumnSpec> CourierColumns { get; } =
    [
        new("Title", "标题", nameof(ContractRowViewModel.Title), nameof(ContractRowViewModel.Title), 160, EveColumnWidthMode.Star),
        new("Issuer", "发布者", nameof(ContractRowViewModel.IssuerText), nameof(ContractRowViewModel.IssuerText), 110, EveColumnWidthMode.Pixel),
        new("Start", "起点", nameof(ContractRowViewModel.StartSystemText), nameof(ContractRowViewModel.StartSystemText), 110, EveColumnWidthMode.Pixel),
        new("End", "终点", nameof(ContractRowViewModel.EndSystemText), nameof(ContractRowViewModel.EndSystemText), 110, EveColumnWidthMode.Pixel),
        new("Jumps", "跳数", nameof(ContractRowViewModel.FourStateJumpText), nameof(ContractRowViewModel.JumpsValue), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center, IsNumeric: true),
        new("Reward", "报酬", nameof(ContractRowViewModel.RewardText), nameof(ContractRowViewModel.RewardPerJumpValue), 110, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, ForegroundResourceKey: "EveAccentGreen", IsNumeric: true),
        new("Collateral", "押金", nameof(ContractRowViewModel.CollateralText), nameof(ContractRowViewModel.PriceValue), 115, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("PerJump", "每跳收益", nameof(ContractRowViewModel.RewardPerJumpText), nameof(ContractRowViewModel.RewardPerJumpValue), 105, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("Volume", "体积 m³", nameof(ContractRowViewModel.VolumeText), nameof(ContractRowViewModel.VolumeText), 85, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
        new("Expired", "剩余", nameof(ContractRowViewModel.ExpiredText), nameof(ContractRowViewModel.ExpiredText), 95, EveColumnWidthMode.Pixel),
    ];

    /// <summary>13 列合同物品明细。</summary>
    public IReadOnlyList<EveGridColumnSpec> DetailColumns { get; } =
    [
        new("TypeId", "ID", nameof(ContractDetailItemRow.TypeId), nameof(ContractDetailItemRow.TypeId), 65, EveColumnWidthMode.Pixel, IsNumeric: true),
        new("Name", "物品名称", nameof(ContractDetailItemRow.Name), nameof(ContractDetailItemRow.Name), 160, EveColumnWidthMode.Star),
        new("Category", "分类", nameof(ContractDetailItemRow.Category), nameof(ContractDetailItemRow.Category), 90, EveColumnWidthMode.Pixel),
        new("Quantity", "数量", nameof(ContractDetailItemRow.Quantity), nameof(ContractDetailItemRow.Quantity), 75, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right, IsNumeric: true),
        new("UnitPrice", "单价", nameof(ContractDetailItemRow.UnitPriceText), nameof(ContractDetailItemRow.UnitPriceText), 100, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
        new("TotalPrice", "合计", nameof(ContractDetailItemRow.TotalPriceText), nameof(ContractDetailItemRow.TotalPriceText), 110, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
        new("Volume", "体积", nameof(ContractDetailItemRow.VolumeText), nameof(ContractDetailItemRow.VolumeText), 75, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Right),
        new("Included", "包含", nameof(ContractDetailItemRow.IsIncludedText), nameof(ContractDetailItemRow.IsIncludedText), 55, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Bpc", "拷贝", nameof(ContractDetailItemRow.IsBlueprintCopyText), nameof(ContractDetailItemRow.IsBlueprintCopyText), 55, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Me", "ME", nameof(ContractDetailItemRow.MeText), nameof(ContractDetailItemRow.MeText), 50, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Te", "TE", nameof(ContractDetailItemRow.TeText), nameof(ContractDetailItemRow.TeText), 50, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Runs", "流程", nameof(ContractDetailItemRow.RunsText), nameof(ContractDetailItemRow.RunsText), 55, EveColumnWidthMode.Pixel, Align: EveColumnAlign.Center),
        new("Note", "备注", nameof(ContractDetailItemRow.NoteText), nameof(ContractDetailItemRow.NoteText), 100, EveColumnWidthMode.Pixel),
    ];

    /// <summary>Switches between 拍卖 / 物品交换 / 运输 tabs.</summary>
    /// <param name="tabIndexText">0, 1, or 2.</param>
    [RelayCommand]
    private void SelectTab(string? tabIndexText)
    {
        if (!int.TryParse(tabIndexText, System.Globalization.NumberStyles.Integer, System.Globalization.CultureInfo.InvariantCulture, out var tabIndex))
        {
            return;
        }

        ActiveTabIndex = tabIndex;
        SelectedType = tabIndex switch
        {
            0 => "拍卖",
            1 => "物品交换",
            2 => "运输",
            _ => "全部",
        };
    }

    partial void OnActiveTabIndexChanged(int value)
    {
        ActiveColumns = value switch
        {
            1 => ExchangeColumns,
            2 => CourierColumns,
            _ => AuctionColumns,
        };
        OnPropertyChanged(nameof(IsAuctionTab));
        OnPropertyChanged(nameof(IsExchangeTab));
        OnPropertyChanged(nameof(IsCourierTab));
        OnPropertyChanged(nameof(ShowDetailPanel));
    }

    /// <summary>合同行。</summary>
    public ObservableCollection<ContractRowViewModel> Rows { get; } = [];

    /// <summary>可选的类型筛选项。</summary>
    public IReadOnlyList<string> TypeOptions { get; } = ["全部", "物品交换", "拍卖", "运输"];

    /// <summary>当前类型筛选。</summary>
    [ObservableProperty]
    public partial string SelectedType { get; set; } = "全部";

    /// <summary>最小价差过滤（文本输入）。</summary>
    [ObservableProperty]
    public partial string MinDiffInput { get; set; } = string.Empty;

    /// <summary>状态栏文案。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>是否正在补齐物品明细。</summary>
    /// <remarks>
    /// 补齐要发几百次 HTTP 请求，几十秒到几分钟；按钮不禁用的话用户会连点，
    /// 而每次都从头选同一批合同，等于把同一批请求发若干遍。
    /// </remarks>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsBusy))]
    [NotifyPropertyChangedFor(nameof(IsNotBusy))]
    public partial bool IsFilling { get; set; }

    /// <summary>是否已做过首次加载。</summary>
    private bool _loaded;

    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>副作用：读 mkt 库。</remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>重新加载合同列表。</summary>
    /// <remarks>副作用：读 mkt 与 ref 库。</remarks>
    [RelayCommand]
    public void Reload()
    {
        Rows.Clear();

        if (_query is null)
        {
            StatusText = "数据库不可用：请检查数据目录下的 market.db";
            return;
        }

        var type = SelectedType switch
        {
            "物品交换" => "item_exchange",
            "拍卖" => "auction",
            "运输" => "courier",
            _ => null,
        };

        double? minDiff = null;
        if (!string.IsNullOrWhiteSpace(MinDiffInput)
            && double.TryParse(MinDiffInput.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out var parsed))
        {
            minDiff = parsed;
        }

        try
        {
            var allRows = _query.List(type, minDiff, 500);
            var issuerFilter = IssuerSearchText?.Trim();

            foreach (var row in allRows)
            {
                var vm = new ContractRowViewModel(row);
                if (!string.IsNullOrWhiteSpace(issuerFilter)
                    && !vm.IssuerText.Contains(issuerFilter, StringComparison.OrdinalIgnoreCase)
                    && !vm.Title.Contains(issuerFilter, StringComparison.OrdinalIgnoreCase))
                {
                    continue;
                }

                if (IsExchangeTab && OnlyBlueprintContracts && !vm.Title.Contains("蓝图", StringComparison.OrdinalIgnoreCase) && !vm.Title.Contains("Blueprint", StringComparison.OrdinalIgnoreCase))
                {
                    continue;
                }

                Rows.Add(vm);
            }

            var allForCounts = _query.List(null, null, 2000);
            AuctionCount = allForCounts.Count(r => string.Equals(r.Type, "auction", StringComparison.Ordinal));
            ExchangeCount = allForCounts.Count(r => string.Equals(r.Type, "item_exchange", StringComparison.Ordinal));
            CourierCount = allForCounts.Count(r => string.Equals(r.Type, "courier", StringComparison.Ordinal));

            var fetched = Rows.Count(r => r.StatusText != "未拉取");
            StatusText = $"共 {Rows.Count} 条合同（{fetched} 条有物品明细）";
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    /// <summary>从 ESI 拉取公开合同。</summary>
    [RelayCommand]
    public async Task FetchContractsAsync()
    {
        if (_refreshService is null)
        {
            StatusText = "拉取合同不可用：未配置 ESI 合同刷新服务";
            return;
        }

        if (IsBusy)
        {
            return;
        }

        _activeCts?.Dispose();
        _activeCts = new CancellationTokenSource();
        IsFetching = true;
        StatusText = $"正在从 ESI 拉取 {CurrentRegionLabel} 合同…";

        try
        {
            IReadOnlyCollection<int>? regionIds = SelectedRegionPreset is { RegionId: > 0 } reg
                ? [reg.RegionId]
                : null;
            var res = await _refreshService.RefreshAsync(regionIds, _activeCts.Token).ConfigureAwait(true);
            Reload();
            StatusText = $"拉取完成：扫描 {res.RegionsScanned} 星域，写入 {res.ContractsWritten} 条合同 · {StatusText}";
        }
        catch (OperationCanceledException)
        {
            StatusText = "已停止拉取合同。";
        }
        catch (Exception ex) when (IsDatabaseFailure(ex) || ex is HttpRequestException)
        {
            StatusText = "拉取失败：" + ex.Message;
        }
        finally
        {
            IsFetching = false;
        }
    }

    /// <summary>停止当前正在进行的拉取或补齐任务。</summary>
    [RelayCommand]
    public void Stop()
    {
        _activeCts?.Cancel();
        StatusText = "正在停止…";
    }

    /// <summary>格式化明细表全部物品为可复制文本。</summary>
    public string FormatAllDetailItemsText()
    {
        if (DetailItems.Count == 0)
        {
            return string.Empty;
        }

        return string.Join(
            Environment.NewLine,
            DetailItems.Select(d => $"{d.Name}\t{d.Quantity}\t{d.UnitPriceText}\t{d.TotalPriceText}"));
    }

    /// <summary>补齐没有物品明细的合同。</summary>
    [RelayCommand]
    public async Task FillItemsAsync()
    {
        if (_itemsFiller is null)
        {
            StatusText = "补齐明细不可用：未配置 ESI 数据源";
            return;
        }

        if (IsBusy)
        {
            return;
        }

        _activeCts?.Dispose();
        _activeCts = new CancellationTokenSource();
        IsFilling = true;
        try
        {
            var progress = new Progress<string>(message => StatusText = message);
            var result = await _itemsFiller
                .FillMissingAsync(maxContracts: 300, progress: progress, ct: _activeCts.Token)
                .ConfigureAwait(true);

            var summary = result.Requested == 0
                ? "没有待补齐的合同"
                : $"补齐完成：写入 {result.Filled} 条（{result.ItemsWritten} 行物品），"
                  + $"已失效 {result.Gone}，待重试 {result.Failed}";

            Reload();
            StatusText = summary + " · " + StatusText;
        }
        catch (OperationCanceledException)
        {
            StatusText = "已停止补齐合同明细。";
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "补齐失败：" + ex.Message;
        }
        finally
        {
            IsFilling = false;
        }
    }

    /// <summary>类型筛选变化时重新加载。</summary>
    /// <param name="value">新值。</param>
    /// <remarks>副作用：读 mkt 库。</remarks>
    partial void OnSelectedTypeChanged(string value)
    {
        if (_loaded)
        {
            Reload();
        }
    }

    /// <summary>判断异常是否来自 SQLite。</summary>
    /// <param name="exception">异常。</param>
    /// <returns>是数据库异常时为 true。</returns>
    /// <remarks>
    /// 按类型命名空间判断而不是引用 SqliteException：Presentation 层不引用
    /// Microsoft.Data.Sqlite（分层护栏），直接写类型名会编译失败。
    /// </remarks>
    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;

    public void Dispose()
    {
        _activeCts?.Cancel();
        _activeCts?.Dispose();
    }
}
