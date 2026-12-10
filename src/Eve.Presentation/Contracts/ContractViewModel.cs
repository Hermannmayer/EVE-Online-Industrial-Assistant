using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Market;
using Eve.Application.Queries;
using Eve.Domain.Contracts;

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
}

/// <summary>合同市场页（v1 七个主导航里的最后一个）。</summary>
/// <remarks>
/// 数据在 mkt.public_contracts / mkt.contract_items（与 v1 同表同列）。
/// 判定算术在 <see cref="ContractAnalysis"/>，本类只做展示与筛选。
/// </remarks>
public sealed partial class ContractViewModel : ViewModelBase
{
    private readonly IContractQuery? _query;
    private readonly IContractItemsFiller? _itemsFiller;

    /// <summary>创建页面。</summary>
    /// <param name="query">合同查询；null 表示数据库不可用。</param>
    /// <param name="itemsFiller">物品明细补齐；null 表示不可用（按钮会给出原因而不是静默无效）。</param>
    public ContractViewModel(IContractQuery? query, IContractItemsFiller? itemsFiller = null)
    {
        _query = query;
        _itemsFiller = itemsFiller;
        StatusText = query is null ? "数据库不可用：请检查数据目录下的 market.db" : "就绪";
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
            foreach (var row in _query.List(type, minDiff, 500))
            {
                Rows.Add(new ContractRowViewModel(row));
            }

            var fetched = Rows.Count(r => r.StatusText != "未拉取");
            StatusText = $"共 {Rows.Count} 条合同（{fetched} 条有物品明细）";
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    /// <summary>补齐没有物品明细的合同。</summary>
    /// <returns>A task that completes when the pass is done.</returns>
    /// <remarks>
    /// 只拉「还没拉过」的那些：拉取标记由补齐器维护，失败的不标记，下一轮自然重试。
    /// 完成后重新加载列表，否则用户看到的还是补齐前的明细状态。
    /// </remarks>
    [RelayCommand]
    public async Task FillItemsAsync()
    {
        if (_itemsFiller is null)
        {
            StatusText = "补齐明细不可用：未配置 ESI 数据源";
            return;
        }

        if (IsFilling)
        {
            return;
        }

        IsFilling = true;
        try
        {
            var progress = new Progress<string>(message => StatusText = message);
            var result = await _itemsFiller
                .FillMissingAsync(maxContracts: 300, progress: progress)
                .ConfigureAwait(true);

            var summary = result.Requested == 0
                ? "没有待补齐的合同"
                : $"补齐完成：写入 {result.Filled} 条（{result.ItemsWritten} 行物品），"
                  + $"已失效 {result.Gone}，待重试 {result.Failed}";

            Reload();
            StatusText = summary + " · " + StatusText;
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
}

