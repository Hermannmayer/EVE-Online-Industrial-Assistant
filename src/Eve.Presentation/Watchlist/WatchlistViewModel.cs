using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Watchlist;

/// <summary>关注列表的一行。</summary>
/// <param name="source">数据源行。</param>
public sealed partial class WatchlistRowViewModel(WatchlistRow source) : ViewModelBase
{
    /// <summary>关注项 id。</summary>
    public long Id => source.Id;

    /// <summary>物品类型 ID。</summary>
    public int TypeId => source.TypeId;

    /// <summary>关注区域 ID。</summary>
    public int RegionId => source.RegionId;

    /// <summary>买入预警阈值。</summary>
    public double? ThresholdBuy => source.ThresholdBuy;

    /// <summary>卖出预警阈值。</summary>
    public double? ThresholdSell => source.ThresholdSell;

    /// <summary>上次记录买价。</summary>
    public double? LastBuyPrice => source.LastBuyPrice;

    /// <summary>上次记录卖价。</summary>
    public double? LastSellPrice => source.LastSellPrice;

    /// <summary>物品名。</summary>
    public string ItemName => string.IsNullOrWhiteSpace(source.ItemName) ? $"#{source.TypeId}" : source.ItemName;

    /// <summary>备注。</summary>
    public string Note => string.IsNullOrWhiteSpace(source.Note) ? "—" : source.Note;

    /// <summary>区域名。</summary>
    public string RegionText => Eve.Domain.Market.TradeHubs.NameOf(source.RegionId);

    /// <summary>加入时的市价。</summary>
    /// <remarks>取不到时显示「—」而不是 0 —— 0 会被误读成「免费」。</remarks>
    public string AddedPriceText => source.AddedPrice is > 0
        ? source.AddedPrice.Value.ToString("N2", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>当前卖价。</summary>
    public string CurrentPriceText => source.LastSellPrice is > 0
        ? source.LastSellPrice.Value.ToString("N2", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>相对加入价的涨跌幅。</summary>
    /// <remarks>
    /// 基准是**加入时的 Jita 卖价**（v1 口径），与关注的市场区域无关 ——
    /// 用关注区域取锚点会让同一物品因关注的市场不同而涨跌%不可比。
    /// 任一端无价时显示「—」，不能把缺值当 0 算（会得出 −100% 或 +∞）。
    /// </remarks>
    public string ChangeText
    {
        get
        {
            if (source.AddedPrice is not > 0 || source.LastSellPrice is not > 0)
            {
                return "—";
            }

            var percent = (source.LastSellPrice.Value - source.AddedPrice.Value) / source.AddedPrice.Value * 100;
            return percent.ToString("+0.00;-0.00;0.00", CultureInfo.InvariantCulture) + "%";
        }
    }

    /// <summary>涨跌方向（供界面着色）。</summary>
    public string ChangeTone
    {
        get
        {
            if (source.AddedPrice is not > 0 || source.LastSellPrice is not > 0)
            {
                return "flat";
            }

            var diff = source.LastSellPrice.Value - source.AddedPrice.Value;
            return diff > 0 ? "up" : diff < 0 ? "down" : "flat";
        }
    }

    /// <summary>买价阈值。</summary>
    public string ThresholdBuyText => source.ThresholdBuy?.ToString("N2", CultureInfo.InvariantCulture) ?? "—";

    /// <summary>卖价阈值。</summary>
    public string ThresholdSellText => source.ThresholdSell?.ToString("N2", CultureInfo.InvariantCulture) ?? "—";

    /// <summary>是否触发了买价预警。</summary>
    /// <remarks>
    /// 语义是「跌到值得买」：当前卖价 **≤** 买入阈值即提示。
    /// 没设阈值、或当前无价，一律不算触发 —— 把「没数据」当成「触发」会让用户白跑一趟。
    /// </remarks>
    public bool BuyAlert => source.ThresholdBuy is > 0
        && source.LastBuyPrice is > 0
        && source.LastBuyPrice.Value <= source.ThresholdBuy.Value;

    /// <summary>是否触发了卖价预警。</summary>
    /// <remarks>语义是「涨到值得卖」：当前买价 **≥** 卖出阈值即提示。</remarks>
    public bool SellAlert => source.ThresholdSell is > 0
        && source.LastSellPrice is > 0
        && source.LastSellPrice.Value >= source.ThresholdSell.Value;

    /// <summary>预警状态文案。</summary>
    public string AlertText => BuyAlert ? "可买入" : SellAlert ? "可卖出" : "—";

    /// <summary>是否触发任意价格预警（用于卡片高亮）。</summary>
    public bool IsAlertTriggered => BuyAlert || SellAlert;

    /// <summary>买价数值（排序用）。</summary>
    public double BuyPriceValue => source.LastBuyPrice ?? 0;

    /// <summary>卖价数值（排序用）。</summary>
    public double SellPriceValue => source.LastSellPrice ?? 0;

    /// <summary>买卖价差百分比（排序用）。</summary>
    public double SpreadPercentValue =>
        source.LastBuyPrice is > 0 && source.LastSellPrice is > 0
            ? (source.LastSellPrice.Value - source.LastBuyPrice.Value) / source.LastBuyPrice.Value * 100.0
            : 0;
}

/// <summary>市场监控页（v1 的 watchlist）。</summary>
/// <remarks>
/// v1 的主导航 7 项之一，v2 之前完全缺失。
/// 数据在 user.watchlist_items，与 v1 同表同列，不改结构。
/// </remarks>
public sealed partial class WatchlistViewModel : ViewModelBase
{
    private readonly IWatchlistQuery? _query;
    private readonly IWatchlistRepository? _repository;

    /// <summary>创建页面。</summary>
    /// <param name="query">关注查询；null 表示数据库不可用。</param>
    /// <param name="repository">关注写入；null 表示只读模式。</param>
    public WatchlistViewModel(IWatchlistQuery? query, IWatchlistRepository? repository = null)
    {
        _query = query;
        _repository = repository;
        StatusText = query is null ? "数据库不可用：请检查数据目录下的 user.db" : "就绪";
    }

    /// <summary>关注行。</summary>
    public ObservableCollection<WatchlistRowViewModel> Rows { get; } = [];

    /// <summary>状态栏文案。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>输入：物品类型 ID。</summary>
    [ObservableProperty]
    public partial string InputTypeId { get; set; } = string.Empty;

    /// <summary>输入：备注。</summary>
    [ObservableProperty]
    public partial string InputNote { get; set; } = string.Empty;

    /// <summary>是否已做过首次加载。</summary>
    private bool _loaded;

    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>副作用：读 user 库。</remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>重新加载关注列表。</summary>
    /// <remarks>副作用：读 user 库与 ref 库。</remarks>
    [RelayCommand]
    public void Reload()
    {
        Rows.Clear();

        if (_query is null)
        {
            StatusText = "数据库不可用：请检查数据目录下的 user.db";
            return;
        }

        try
        {
            foreach (var row in _query.ListAll())
            {
                Rows.Add(new WatchlistRowViewModel(row));
            }

            var alertCount = Rows.Count(r => r.BuyAlert || r.SellAlert);
            StatusText = $"共 {Rows.Count} 项关注" + (alertCount > 0 ? $"，{alertCount} 项触发预警" : "，无预警");
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    /// <summary>加入关注。</summary>
    /// <remarks>
    /// 副作用：写 user.watchlist_items，其中 added_price 取当前 Jita 卖价作锚点。
    /// 类型 ID 非法时拒绝并提示，**不静默忽略** —— 静默会让用户以为加进去了。
    /// </remarks>
    [RelayCommand]
    public void Add()
    {
        if (_repository is null)
        {
            StatusText = "只读模式：无法加入关注。";
            return;
        }

        if (!int.TryParse(InputTypeId.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId)
            || typeId <= 0)
        {
            StatusText = "请输入有效的物品类型 ID（正整数）。";
            return;
        }

        try
        {
            var id = _repository.Add(typeId, 10000002, string.IsNullOrWhiteSpace(InputNote) ? null : InputNote.Trim());

            if (id is null)
            {
                StatusText = "加入失败。";
                return;
            }

            StatusText = $"已加入关注（类型 {typeId}）。";
            InputTypeId = string.Empty;
            InputNote = string.Empty;
            Reload();
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "写入失败：" + ex.Message;
        }
    }

    /// <summary>移除选中项。</summary>
    /// <param name="row">要移除的行。</param>
    /// <remarks>副作用：删 user.watchlist_items 的一行。</remarks>
    [RelayCommand]
    public void Remove(WatchlistRowViewModel? row)
    {
        if (_repository is null || row is null)
        {
            StatusText = "只读模式或未选中行。";
            return;
        }

        try
        {
            var ok = _repository.Remove(row.Id);
            StatusText = ok ? $"已移除 {row.ItemName}。" : "移除失败（可能已被删除）。";

            if (ok)
            {
                Reload();
            }
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "删除失败：" + ex.Message;
        }
    }

    /// <summary>保存买卖价预警阈值。</summary>
    /// <param name="row">目标关注行。</param>
    /// <param name="buy">低价/买入阈值；null 表示清除。</param>
    /// <param name="sell">高价/卖出阈值；null 表示清除。</param>
    /// <returns>是否保存成功。</returns>
    public bool SaveThresholds(WatchlistRowViewModel? row, double? buy, double? sell)
    {
        if (_repository is null || row is null)
        {
            StatusText = "只读模式或未选中关注项。";
            return false;
        }

        try
        {
            var ok = _repository.SetThresholds(row.Id, buy, sell);
            StatusText = ok ? $"已保存 {row.ItemName} 的预警阈值。" : "未更新任何预警行。";
            if (ok)
            {
                Reload();
            }

            return ok;
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "保存预警失败：" + ex.Message;
            return false;
        }
    }

    /// <summary>判断异常是否来自 SQLite。</summary>
    /// <param name="exception">异常。</param>
    /// <returns>是数据库异常时为 true。</returns>
    /// <remarks>
    /// 按**类型命名空间**判断而不是引用 SqliteException：Presentation 层不引用
    /// Microsoft.Data.Sqlite（分层护栏），直接写类型名会编译失败。
    /// 纯判断，无副作用。
    /// </remarks>
    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}
