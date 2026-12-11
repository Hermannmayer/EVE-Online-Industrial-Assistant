using System.Collections.ObjectModel;
using System.Diagnostics;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Esi;
using Eve.Application.Market;
using Eve.Domain.Market;
using Eve.Application.Orders;
using Eve.Application.Schema;
using Eve.Application.Sde;
using Eve.Application.Settings;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Services;

namespace Eve.Presentation.Settings;

/// <summary>设置页：ESI 应用配置与角色授权。</summary>
/// <remarks>
/// <para>
/// 登录流程分两步：<c>BeginAsync</c> 拿到授权地址后立刻开浏览器，
/// 再等回调。所以「授权」按钮点下去不是阻塞到最后 —— 用户能看到浏览器弹出来，
/// 知道该去做什么。合成一步的话，界面会先卡住几秒再突然弹浏览器。
/// </para>
/// <para>
/// **失败要说清是哪一步**：回调超时、state 不符、缺 scope、网络不通，
/// 用户能采取的行动完全不同（重新登录 / 检查代理 / 去门户勾权限）。
/// </para>
/// </remarks>
public sealed partial class SettingsViewModel : ViewModelBase
{
    private readonly IAppSettingsStore? _settings;
    private readonly IEsiLoginFlow? _login;
    private readonly IEsiTokenStore? _tokens;
    private readonly IEsiLoginOptionsFactory? _optionsFactory;
    private readonly ISdeImportService? _sde;
    private readonly IPriceRefreshService? _prices;
    private readonly IPriceHistoryRefreshService? _history;
    private readonly IContractRefreshService? _contracts;
    private readonly IOrderImportService? _orderImport;
    private readonly IDialogService? _dialogs;
    private readonly IInitPipelineService? _initPipeline;

    /// <summary>创建页面。</summary>
    /// <param name="settings">设置读写。</param>
    /// <param name="login">授权流程。</param>
    /// <param name="tokens">令牌仓储（用于列出已授权角色）。</param>
    /// <param name="optionsFactory">按当前 client id 造授权配置。</param>
    public SettingsViewModel(
        IAppSettingsStore? settings = null,
        IEsiLoginFlow? login = null,
        IEsiTokenStore? tokens = null,
        IEsiLoginOptionsFactory? optionsFactory = null,
        ISdeImportService? sde = null,
        IPriceRefreshService? prices = null,
        IPriceHistoryRefreshService? history = null,
        IContractRefreshService? contracts = null,
        IOrderImportService? orderImport = null,
        IDialogService? dialogs = null,
        IInitPipelineService? initPipeline = null)
    {
        _prices = prices;
        _history = history;
        _contracts = contracts;
        _orderImport = orderImport;
        _dialogs = dialogs;
        _initPipeline = initPipeline;
        _sde = sde;
        _settings = settings;
        _login = login;
        _tokens = tokens;
        _optionsFactory = optionsFactory;

        if (settings is null)
        {
            StatusText = "设置不可用：数据目录无法访问。";
            return;
        }

        var loaded = settings.Load();
        EsiClientId = loaded.EsiClientId ?? string.Empty;
        AutoDailyBackup = loaded.AutoDailyBackup;
        IsDarkTheme = !string.Equals(loaded.ThemeMode, "Light", StringComparison.OrdinalIgnoreCase);
        AutoUpdateIntervalMinutes = Math.Clamp(loaded.AutoUpdateIntervalMinutes, 1, 240);
        StatusText = string.IsNullOrWhiteSpace(EsiClientId)
            ? "尚未配置 ESI 应用。填入 client id 后即可授权角色。"
            : "就绪";

        LoadAi();
        _ = RefreshCharactersAsync();
        _ = RefreshSdeStateAsync();
    }

    /// <summary>行情刷新的状态文案。</summary>
    [ObservableProperty]
    public partial string AiBaseUrl { get; set; } = string.Empty;

    /// <summary>AI 模型 id。</summary>
    [ObservableProperty]
    public partial string AiModel { get; set; } = string.Empty;

    /// <summary>AI API Key。</summary>
    [ObservableProperty]
    public partial string AiApiKey { get; set; } = string.Empty;

    /// <summary>AI 配置的保存状态。</summary>
    [ObservableProperty]
    public partial string AiStatus { get; set; } = string.Empty;

    /// <summary>是否每天自动备份用户数据。</summary>
    [ObservableProperty]
    public partial bool AutoDailyBackup { get; set; } = true;

    partial void OnAutoDailyBackupChanged(bool value)
    {
        if (_settings is null)
        {
            return;
        }

        var current = _settings.Load();
        if (current.AutoDailyBackup != value)
        {
            _settings.Save(current with { AutoDailyBackup = value });
        }
    }

    /// <summary>是否启用深色主题。</summary>
    [ObservableProperty]
    public partial bool IsDarkTheme { get; set; } = true;

    /// <summary>自动刷新行情间隔（分钟）。</summary>
    [ObservableProperty]
    public partial decimal AutoUpdateIntervalMinutes { get; set; } = 30m;

    partial void OnIsDarkThemeChanged(bool value)
    {
        if (_settings is null)
        {
            return;
        }

        var mode = value ? "Dark" : "Light";
        var current = _settings.Load();
        if (!string.Equals(current.ThemeMode, mode, StringComparison.OrdinalIgnoreCase))
        {
            _settings.Save(current with { ThemeMode = mode });
        }
    }

    partial void OnAutoUpdateIntervalMinutesChanged(decimal value)
    {
        if (_settings is null)
        {
            return;
        }

        var clamped = Math.Clamp((int)Math.Round(value), 1, 240);
        var current = _settings.Load();
        if (current.AutoUpdateIntervalMinutes != clamped)
        {
            _settings.Save(current with { AutoUpdateIntervalMinutes = clamped });
        }
    }

    /// <summary>显示关于弹窗。</summary>
    [RelayCommand]
    private async Task ShowAboutAsync()
    {
        if (_dialogs is null)
        {
            return;
        }

        var info = $"EVE 商人助手 (v2 C# / Avalonia)\n" +
                   $"运行环境：.NET {Environment.Version}\n" +
                   $"当前主题：{(IsDarkTheme ? "深色" : "浅色")}\n" +
                   $"自动刷新间隔：{AutoUpdateIntervalMinutes} 分钟";
        await _dialogs.AlertAsync("关于 EVE 商人助手", info).ConfigureAwait(true);
    }

    /// <summary>打开 10 步 DAG 数据初始化向导。</summary>
    [RelayCommand]
    private async Task OpenInitWizardAsync()
    {
        if (_dialogs is null || _initPipeline is null)
        {
            SdeStatus = "初始化向导服务不可用。";
            return;
        }

        await _dialogs.ShowCustomAsync<InitWizardViewModel, bool>(
            new InitWizardViewModel(_initPipeline, autoMode: false));
        await RefreshSdeStateAsync();
    }

    /// <summary>保存 AI 配置。</summary>
    /// <remarks>副作用：写设置文件。</remarks>
    [RelayCommand]
    public void SaveAi()
    {
        if (_settings is null)
        {
            AiStatus = "无法保存：设置存储不可用。";
            return;
        }

        var current = _settings.Load();
        _settings.Save(current with
        {
            AiBaseUrl = string.IsNullOrWhiteSpace(AiBaseUrl) ? null : AiBaseUrl.Trim(),
            AiModel = string.IsNullOrWhiteSpace(AiModel) ? null : AiModel.Trim(),
            AiApiKey = string.IsNullOrWhiteSpace(AiApiKey) ? null : AiApiKey.Trim(),
        });

        AiStatus = "已保存。回到「AI 助手」页即可使用。";
    }

    /// <summary>读回已存的 AI 配置。</summary>
    /// <remarks>纯读取，无副作用。</remarks>
    private void LoadAi()
    {
        var settings = _settings?.Load();
        if (settings is null)
        {
            return;
        }

        AiBaseUrl = settings.AiBaseUrl ?? string.Empty;
        AiModel = settings.AiModel ?? string.Empty;
        AiApiKey = settings.AiApiKey ?? string.Empty;
        AiStatus = settings.IsAiConfigured
            ? "已配置。"
            : "还没配置完整（端点 / 模型 / Key 三项都要填）。";
    }

    /// <summary>行情刷新的状态文案。</summary>
    [ObservableProperty]
    public partial string PriceStatus { get; set; } = "价格快照会随时间过期，建议定期更新。";

    /// <summary>是否正在更新价格。</summary>
    [ObservableProperty]
    public partial bool IsRefreshingPrices { get; set; }

    /// <summary>更新市场基础价格。</summary>
    /// <remarks>
    /// 副作用：调 ESI、写 mkt.market_prices。
    /// **这是 v2 之前缺失的能力**：没有它，界面上的 ISK 数字会静默过期 ——
    /// 旧价格看起来完全正常，只是不再是真的。
    /// 实测：补上之前库里快照停在 7 天前，三钛合金显示 3.96 而实际已是 2.97。
    /// </remarks>
    /// <summary>Read the newest order export from the game's default directory.</summary>
    /// <remarks>
    /// <para>
    /// The file is a local CSV the game writes on demand, so a missing one is a normal
    /// state, not an error -- the message says where to export from instead of failing.
    /// </para>
    /// <para>
    /// An export older than the last ESI sync is refused: ESI is authoritative, and
    /// letting an older file win would make the change detection believe live orders had
    /// been filled, which then moves real wallet figures.
    /// </para>
    /// </remarks>
    [RelayCommand]
    public async Task ImportOrdersAsync()
    {
        if (_orderImport is null)
        {
            PriceStatus = "不可用：数据库未就绪。";
            return;
        }

        PriceStatus = "正在读取订单导出文件…";
        try
        {
            var result = await _orderImport.ImportLatestAsync().ConfigureAwait(true);
            var changes = result.Changes?.Count ?? 0;
            PriceStatus = result.Ok
                ? result.Message + (changes > 0 ? $" 检测到 {changes} 笔成交/撤单。" : " 没有变动。")
                : result.Message;
        }
        catch (IOException ex)
        {
            PriceStatus = "读取订单文件失败：" + ex.Message;
        }
    }

    /// <summary>拉取公开合同（合同市场页的数据源）。</summary>
    /// <remarks>
    /// The contract table has no other writer, so without this the page keeps showing
    /// contracts from whenever an older importer last ran -- measured at 28 days stale.
    /// A partial listing is discarded rather than applied, because it says nothing about
    /// which contracts actually disappeared.
    /// </remarks>
    [RelayCommand]
    public async Task RefreshContractsAsync()
    {
        if (_contracts is null)
        {
            PriceStatus = "不可用：数据库未就绪。";
            return;
        }

        PriceStatus = "正在拉取公开合同（四个贸易枢纽，需要几分钟）…";
        try
        {
            var result = await _contracts.RefreshAsync().ConfigureAwait(true);
            PriceStatus = result.IncompleteRegions > 0
                ? $"完成，但 {result.IncompleteRegions} 个区域拉取不完整（已保留旧数据）："
                    + $"写入 {result.ContractsWritten} 条，清理 {result.ContractsRemoved} 条过期的。"
                : $"已更新 {result.RegionsScanned} 个区域的合同：写入 {result.ContractsWritten} 条，"
                    + $"清理 {result.ContractsRemoved} 条已消失的。";
        }
        catch (HttpRequestException)
        {
            PriceStatus = "拉取失败：网络不可达。";
        }
        catch (TaskCanceledException)
        {
            PriceStatus = "拉取超时。";
        }
    }

    /// <summary>拉取行情历史（大盘图表与 MarketAnalyzer 的数据源）。</summary>
    /// <remarks>
    /// Separate from the price refresh: that fills the current order book, this fills
    /// mkt.price_history. Without it the market-pulse chart silently ages -- when this was
    /// written the newest row was nine days old and nothing in the UI could refresh it.
    /// </remarks>
    [RelayCommand]
    public async Task RefreshHistoryAsync()
    {
        if (_history is null)
        {
            PriceStatus = "不可用：数据库未就绪。";
            return;
        }

        PriceStatus = "正在拉取行情历史（几百个物品，需要几分钟）…";
        try
        {
            var result = await _history.RefreshAsync().ConfigureAwait(true);
            PriceStatus = result.TypesFetched == 0
                ? $"历史已是最新（{result.TypesSkipped} 个物品今日已更新）。"
                : $"已更新 {result.TypesFetched} 个物品的历史，写入 {result.RowsWritten} 行"
                    + $"（{result.TypesSkipped} 个今日已是最新，已跳过）。";
        }
        catch (HttpRequestException)
        {
            PriceStatus = "拉取失败：网络不可达。";
        }
        catch (TaskCanceledException)
        {
            PriceStatus = "拉取超时。";
        }
    }

    [RelayCommand]
    public async Task RefreshPricesAsync()
    {
        if (IsRefreshingPrices)
        {
            return;
        }

        if (_prices is null)
        {
            PriceStatus = "不可用：数据库未就绪。";
            return;
        }

        IsRefreshingPrices = true;
        PriceStatus = "正在从 ESI 拉取价格…";
        try
        {
            var result = await _prices.RefreshAsync().ConfigureAwait(true);

            PriceStatus = result.Updated == 0
                ? "拉取失败或没有可用数据（网络问题？）。价格未变。"
                : $"已更新 {result.Updated} 种物品：" +
                    $"{result.Adjusted} 条用 adjusted_price，" +
                    $"{result.Fallback} 条用 average 兜底，" +
                    $"{result.Skipped} 条因无有效价跳过。";
        }
        catch (HttpRequestException ex)
        {
            PriceStatus = "更新失败（网络）：" + ex.Message;
        }
        catch (TaskCanceledException)
        {
            PriceStatus = "更新超时。";
        }
        finally
        {
            IsRefreshingPrices = false;
        }
    }

    /// <summary>是否正在更新订单簿。</summary>
    [ObservableProperty]
    public partial bool IsRefreshingOrderBook { get; set; }

    /// <summary>更新区域订单簿（真实的买卖盘口价）。</summary>
    /// <remarks>
    /// <para>
    /// **这与「更新价格」是两件不同的事，不能混**：
    /// </para>
    /// <list type="bullet">
    /// <item><description>「更新价格」拉 /markets/prices/，只写 adjusted_price（工业估值），1 次请求、2 秒。</description></item>
    /// <item><description>「更新订单簿」拉 /markets/{region}/orders/，写 buy_price / sell_price（真实盘口）。</description></item>
    /// </list>
    /// <para>
    /// **库存估值、套利、缺口清单都依赖后者** —— 没有订单簿数据时那些数字全是「—」。
    /// </para>
    /// </remarks>
    [RelayCommand]
    public async Task RefreshOrderBookAsync()
    {
        if (IsRefreshingOrderBook)
        {
            return;
        }

        if (_prices is null)
        {
            PriceStatus = "不可用：数据库未就绪。";
            return;
        }

        IsRefreshingOrderBook = true;
        PriceStatus = "正在拉取吉他订单簿…";
        try
        {
            var result = await _prices.RefreshOrderBookAsync().ConfigureAwait(true);

            PriceStatus = result.Error is not null
                ? "订单簿拉取失败：" + result.Error
                : $"订单簿已更新：{result.Pages} 页 / {result.Orders:N0} 条订单 / {result.Items:N0} 种物品。";
        }
        catch (HttpRequestException ex)
        {
            PriceStatus = "订单簿更新失败（网络）：" + ex.Message;
        }
        finally
        {
            IsRefreshingOrderBook = false;
        }
    }

    /// <summary>SDE 数据的状态描述（给用户看的一句话）。</summary>
    [ObservableProperty]
    public partial string SdeStatus { get; set; } = "尚未检查";

    /// <summary>是否正在导入 SDE。</summary>
    /// <remarks>导入要写库、下载 112 MB，重复点会互相打断，所以按钮要禁用。</remarks>
    [ObservableProperty]
    public partial bool IsImportingSde { get; set; }

    /// <summary>导入进度（0–1）。</summary>
    [ObservableProperty]
    public partial double SdeProgress { get; set; }

    /// <summary>刷新 SDE 状态。</summary>
    /// <remarks>纯读取，无副作用。</remarks>
    [RelayCommand]
    public async Task RefreshSdeStateAsync()
    {
        if (_sde is null)
        {
            SdeStatus = "SDE 导入不可用：缺少组件。";
            return;
        }

        try
        {
            var state = await _sde.GetStateAsync().ConfigureAwait(true);

            SdeStatus = state switch
            {
                { IsExtracted: true } => $"已就绪（{state.ExtractedAt:yyyy-MM-dd HH:mm} 解压）",
                { IsDownloaded: true } => $"已下载 {state.Bytes / 1024 / 1024} MB，尚未解压",
                _ => "尚未下载（约 112 MB）",
            };
        }
        catch (InvalidOperationException ex)
        {
            SdeStatus = "读取 SDE 状态失败：" + ex.Message;
        }
        catch (IOException ex)
        {
            SdeStatus = "读取 SDE 状态失败：" + ex.Message;
        }
    }

    /// <summary>下载并导入全部 SDE 数据。</summary>
    /// <remarks>
    /// 副作用：下载 112 MB、解压、写 ref / bp 两库。
    /// **不抛异常给 UI**：导入失败是预期结果，状态栏说清楚哪一步没成就行。
    /// </remarks>
    [RelayCommand]
    public async Task ImportSdeAsync()
    {
        if (IsImportingSde)
        {
            return;
        }

        if (_sde is null)
        {
            SdeStatus = "SDE 导入不可用：缺少组件。";
            return;
        }

        IsImportingSde = true;
        SdeProgress = 0;
        try
        {
            var progress = new Progress<double>(value => SdeProgress = value);
            var status = new Progress<string>(text => SdeStatus = text);

            var summary = await _sde.ImportAllAsync(progress, status).ConfigureAwait(true);

            SdeStatus = $"导入完成：物品 {summary.Items}，蓝图 {summary.BlueprintProducts}/"
                + $"{summary.BlueprintMaterials}/{summary.BlueprintActivities}，"
                + $"空间站 {summary.Stations}，地图 {summary.Regions}/{summary.Constellations}/{summary.Systems}，"
                + $"回收配方 {summary.ReprocessingMaterials}（{summary.ReprocessingItems} 种物品），"
                // 市场分组把「行数」与「有名字的行数」一起显示：只报行数时，
                // 名字全空也会显示成成功（读错字段的典型表现）。
                + $"市场分组 {summary.MarketGroups}（{summary.MarketGroupsNamed} 个有名字）";

            await RefreshSdeStateAsync().ConfigureAwait(true);
        }
        catch (IOException ex)
        {
            SdeStatus = "导入失败（磁盘或网络）：" + ex.Message;
        }
        catch (InvalidOperationException ex)
        {
            SdeStatus = "导入失败：" + ex.Message;
        }
        catch (TaskCanceledException)
        {
            SdeStatus = "导入已取消。";
        }
        finally
        {
            IsImportingSde = false;
        }
    }

    /// <summary>ESI 应用的 client id。</summary>
    [ObservableProperty]
    public partial string EsiClientId { get; set; } = string.Empty;

    /// <summary>状态栏。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>是否正在授权。</summary>
    [ObservableProperty]
    public partial bool IsAuthorizing { get; set; }

    /// <summary>已授权角色。</summary>
    public ObservableCollection<string> Characters { get; } = [];

    /// <summary>保存 client id。</summary>
    /// <remarks>副作用：写设置文件。</remarks>
    [RelayCommand]
    public void SaveClientId()
    {
        if (_settings is null)
        {
            return;
        }

        var value = EsiClientId.Trim();
        _settings.Save(new AppSettings(string.IsNullOrWhiteSpace(value) ? null : value));
        EsiClientId = value;
        StatusText = string.IsNullOrWhiteSpace(value)
            ? "已清空 client id。"
            : "已保存。现在可以点「授权新角色」。";
    }

    /// <summary>开始一次授权：开浏览器，然后等回调。</summary>
    /// <remarks>副作用：写设置、开浏览器、写令牌库。</remarks>
    [RelayCommand]
    public async Task AuthorizeAsync()
    {
        if (IsAuthorizing)
        {
            return;
        }

        if (_login is null || _optionsFactory is null || _tokens is null)
        {
            StatusText = "授权功能不可用：缺少 ESI 组件。";
            return;
        }

        var clientId = EsiClientId.Trim();
        if (string.IsNullOrWhiteSpace(clientId))
        {
            StatusText = "请先填入 ESI 应用的 client id 并保存。";
            return;
        }

        IsAuthorizing = true;
        try
        {
            StatusText = "正在打开浏览器…请在页面上登录并授权。";

            var attempt = await _login.BeginAsync().ConfigureAwait(true);

            // 立刻开浏览器：用户要能看到它弹出来，否则会以为按钮没反应。
            TryOpenBrowser(attempt.AuthorizeUrl);

            StatusText = $"已打开授权页。等待回调中（最多 {_optionsFactory.Timeout.TotalMinutes:0} 分钟）…";

            var token = await _login.WaitForCallbackAsync(attempt).ConfigureAwait(true);
            await _tokens.SaveAsync(token).ConfigureAwait(true);

            StatusText = $"授权成功：{token.CharacterName}。";
            await RefreshCharactersAsync().ConfigureAwait(true);
        }
        catch (EsiAuthException ex)
        {
            StatusText = "授权失败：" + ex.Message;
        }
        catch (EsiRequestException ex)
        {
            StatusText = "授权失败：" + ex.Message;
        }
        finally
        {
            _login.Abort();
            IsAuthorizing = false;
        }
    }

    /// <summary>重新读取已授权角色。</summary>
    /// <remarks>纯读取（令牌解密由仓储负责）。</remarks>
    [RelayCommand]
    public async Task RefreshCharactersAsync()
    {
        Characters.Clear();
        if (_tokens is null)
        {
            return;
        }

        try
        {
            var all = await _tokens.ListAsync().ConfigureAwait(true);
            foreach (var token in all)
            {
                Characters.Add(token.CharacterName);
            }

            var unreadable = _tokens.GetUnreadableCount();
            if (unreadable > 0)
            {
                StatusText = $"有 {unreadable} 个角色无法解密（可能是换了机器或用户），需要重新授权。";
            }
        }
        catch (EsiAuthException ex)
        {
            StatusText = "读取角色失败：" + ex.Message;
        }
        catch (Exception ex) when (ex.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true)
        {
            StatusText = "令牌库尚未初始化，请先导入数据或进行首次授权。";
        }
    }

    /// <summary>尽力打开系统浏览器；失败不影响流程。</summary>
    /// <param name="url">要打开的地址。</param>
    /// <remarks>
    /// 打不开浏览器时**不报错**：授权地址已经算好，用户可以从状态栏复制自行打开。
    /// 因为「默认浏览器没配好」而让整个授权流程失败是不合理的。
    /// </remarks>
    private static void TryOpenBrowser(string url)
    {
        try
        {
            Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
        }
        catch (System.ComponentModel.Win32Exception)
        {
            // 没有默认浏览器：用户可自行复制地址。
        }
        catch (InvalidOperationException)
        {
        }
    }
}

/// <summary>按当前配置造 <see cref="EsiLoginOptions"/> 的工厂。</summary>
/// <remarks>
/// 单独抽出来是因为 client id 会在设置页被改：授权流程若在构造时就吃掉一个固定值，
/// 用户改完 client id 还得重启程序才生效。
/// </remarks>
