using System.Collections.Concurrent;
using System.Diagnostics;
using System.Text.Json.Nodes;
using Eve.Application.Icons;
using Eve.Application.Market;
using Eve.Application.Schema;
using Eve.Domain.Sde;
using Eve.Infrastructure.Data;
using Microsoft.Extensions.Logging;

namespace Eve.Infrastructure.Sde;

/// <summary>10 步 DAG 数据初始化流水线（严格对照 v1 services/init_service.py）。</summary>
public sealed class InitPipelineService : IInitPipelineService
{
    private const string IndustrySystemsUrl = "https://esi.evetech.net/latest/industry/systems/?datasource=tranquility";

    private static readonly IReadOnlyList<InitStepDescriptor> StepDefinitions =
    [
        new("schema", "数据库结构", NeedsNetwork: false, Critical: true, DependsOn: []),
        new("items", "物品数据", NeedsNetwork: true, Critical: true, DependsOn: ["schema"]),
        new("price_baseline", "价格基础数据", NeedsNetwork: true, Critical: false, DependsOn: ["schema"]),
        new("industry", "工业数据", NeedsNetwork: true, Critical: true, DependsOn: ["schema"]),
        new("blueprints", "蓝图数据", NeedsNetwork: true, Critical: true, DependsOn: ["schema"]),
        new("sde_core", "SDE扩展数据(星系/设施)", NeedsNetwork: false, Critical: true, DependsOn: ["schema"]),
        new("implants", "植入体数据", NeedsNetwork: true, Critical: false, DependsOn: ["items"]),
        new("rigs", "结构改装件数据", NeedsNetwork: true, Critical: false, DependsOn: ["items"]),
        new("icons", "物品图标", NeedsNetwork: true, Critical: false, DependsOn: ["items"]),
        new("sde_data", "SDE扩展数据(分类)", NeedsNetwork: false, Critical: true, DependsOn: ["items", "blueprints", "sde_core"]),
    ];

    private readonly ISchemaInitializer _schema;
    private readonly ISdeDownloader _downloader;
    private readonly EveDatabase _database;
    private readonly EveDatabasePaths _paths;
    private readonly IPriceRefreshService _priceRefresh;
    private readonly HttpClient _http;
    private readonly IIconCacheService? _icons;
    private readonly ILogger<InitPipelineService> _logger;

    public InitPipelineService(
        ISchemaInitializer schema,
        ISdeDownloader downloader,
        EveDatabase database,
        EveDatabasePaths paths,
        IPriceRefreshService priceRefresh,
        HttpClient http,
        IIconCacheService? icons = null,
        ILogger<InitPipelineService>? logger = null)
    {
        ArgumentNullException.ThrowIfNull(schema);
        ArgumentNullException.ThrowIfNull(downloader);
        ArgumentNullException.ThrowIfNull(database);
        ArgumentNullException.ThrowIfNull(paths);
        ArgumentNullException.ThrowIfNull(priceRefresh);
        ArgumentNullException.ThrowIfNull(http);

        _schema = schema;
        _downloader = downloader;
        _database = database;
        _paths = paths;
        _priceRefresh = priceRefresh;
        _http = http;
        _icons = icons;
        _logger = logger ?? Microsoft.Extensions.Logging.Abstractions.NullLogger<InitPipelineService>.Instance;
    }

    /// <inheritdoc />
    public IReadOnlyList<InitStepDescriptor> Steps => StepDefinitions;

    /// <inheritdoc />
    public Task<BootstrapReadiness> CheckReadinessAsync(CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        return Task.FromResult(DatabaseReadiness.InspectContent(_paths));
    }

    /// <inheritdoc />
    public async Task<IReadOnlyDictionary<string, bool>> CheckStepStatusAsync(CancellationToken ct = default)
    {
        var details = await CheckStepDetailsAsync(ct).ConfigureAwait(false);
        return details.ToDictionary(kv => kv.Key, kv => kv.Value.IsReady, StringComparer.Ordinal);
    }

    /// <inheritdoc />
    public Task<IReadOnlyDictionary<string, InitStepCheckResult>> CheckStepDetailsAsync(CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        var readiness = DatabaseReadiness.InspectContent(_paths);
        var industryCount = QueryTableCount(_paths.Ref, "industry_system_costs");
        var solarCount = QueryTableCount(_paths.Ref, "solar_system");
        var stationCount = QueryTableCount(_paths.Ref, "station");
        var dogmaCount = QueryTableCount(_paths.Ref, "item_dogma");
        var rigsCount = QueryTableCount(_paths.Ref, "structure_rigs");
        var marketTreeCount = QueryTableCount(_paths.Ref, "market_tree");
        var refineCount = QueryTableCount(_paths.Ref, "type_materials");
        var iconCount = CountCachedIcons(_paths.Ref);

        var itemsReady = readiness.NamedItemsCount >= BootstrapReadiness.ItemsNamedReadyThreshold
                         && readiness.MissingNameRatio < BootstrapReadiness.MaxMissingNameRatio;
        var bpReady = readiness.BlueprintActivitiesCount > BootstrapReadiness.MinBlueprintActivities;
        var sdeCoreReady = solarCount >= 5000;
        var sdeDataReady = marketTreeCount >= 500;

        var map = new Dictionary<string, InitStepCheckResult>(StringComparer.Ordinal)
        {
            ["schema"] = new(
                readiness.AllFilesPresent,
                readiness.AllFilesPresent ? "4/4 数据库文件完整" : $"缺失部分数据库（{string.Join(", ", readiness.MissingAliases)}）"),
            ["items"] = new(
                itemsReady,
                itemsReady
                    ? $"已就绪 · {readiness.NamedItemsCount:N0} 条物品（缺名率 {readiness.MissingNameRatio:P1}）"
                    : $"未完成 · 当前 {readiness.NamedItemsCount:N0} 条（需 ≥ {BootstrapReadiness.ItemsNamedReadyThreshold:N0}）"),
            ["price_baseline"] = new(
                readiness.MarketPricesCount > 0,
                readiness.MarketPricesCount > 0
                    ? $"已就绪 · {readiness.MarketPricesCount:N0} 条行情基准"
                    : "未完成 · 0 条"),
            ["industry"] = new(
                industryCount > 0,
                industryCount > 0
                    ? $"已就绪 · {industryCount:N0} 条星系工业指数"
                    : "未完成 · 0 条"),
            ["blueprints"] = new(
                bpReady,
                bpReady
                    ? $"已就绪 · {readiness.BlueprintActivitiesCount:N0} 条蓝图活动"
                    : $"未完成 · 当前 {readiness.BlueprintActivitiesCount:N0} 条（需 > {BootstrapReadiness.MinBlueprintActivities:N0}）"),
            ["sde_core"] = new(
                sdeCoreReady,
                sdeCoreReady
                    ? $"已就绪 · {solarCount:N0} 星系 / {stationCount:N0} 空间站"
                    : $"未完成 · 当前 {solarCount:N0} 星系（需 ≥ 5,000）"),
            ["implants"] = new(
                dogmaCount > 0,
                dogmaCount > 0
                    ? $"已就绪 · {dogmaCount:N0} 条植入体属性"
                    : "未完成 · 0 条"),
            ["rigs"] = new(
                rigsCount > 0,
                rigsCount > 0
                    ? $"已就绪 · {rigsCount:N0} 条建筑改装件"
                    : "未完成 · 0 条"),
            ["icons"] = new(
                true,
                iconCount > 0
                    ? $"本地已缓存 {iconCount:N0} 个图标"
                    : "本地已缓存 0 个图标（按需下载）"),
            ["sde_data"] = new(
                sdeDataReady,
                sdeDataReady
                    ? $"已就绪 · {marketTreeCount:N0} 个市场分类 / {refineCount:N0} 条回收配方"
                    : $"未完成 · 当前 {marketTreeCount:N0} 个市场分类（需 ≥ 500）"),
        };

        return Task.FromResult<IReadOnlyDictionary<string, InitStepCheckResult>>(map);
    }

    /// <inheritdoc />
    public async Task<bool> RunAsync(
        IReadOnlySet<string>? onlySteps = null,
        IProgress<InitStepProgress>? progress = null,
        CancellationToken ct = default)
    {
        var results = new ConcurrentDictionary<string, InitStepState>(StringComparer.Ordinal);
        var tasks = new Dictionary<string, Task>(StringComparer.Ordinal);

        foreach (var step in StepDefinitions)
        {
            results[step.Key] = InitStepState.Pending;
        }

        foreach (var step in StepDefinitions)
        {
            tasks[step.Key] = ExecuteStepWhenReadyAsync(step, onlySteps, results, tasks, progress, ct);
        }

        await Task.WhenAll(tasks.Values).ConfigureAwait(false);

        foreach (var step in StepDefinitions)
        {
            if (!step.Critical)
            {
                continue;
            }

            if (onlySteps is not null && !onlySteps.Contains(step.Key))
            {
                continue;
            }

            if (!results.TryGetValue(step.Key, out var state) || state != InitStepState.Completed)
            {
                return false;
            }
        }

        return true;
    }

    private async Task ExecuteStepWhenReadyAsync(
        InitStepDescriptor step,
        IReadOnlySet<string>? onlySteps,
        ConcurrentDictionary<string, InitStepState> results,
        IReadOnlyDictionary<string, Task> tasks,
        IProgress<InitStepProgress>? progress,
        CancellationToken ct)
    {
        if (step.DependsOn.Count > 0)
        {
            await Task.WhenAll(step.DependsOn.Select(dep => tasks[dep])).ConfigureAwait(false);
        }

        if (ct.IsCancellationRequested)
        {
            results[step.Key] = InitStepState.Cancelled;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Cancelled, 0, "已取消"));
            return;
        }

        var depFailed = step.DependsOn.Any(dep =>
            results.TryGetValue(dep, out var depState)
            && depState is InitStepState.Failed or InitStepState.Cancelled);

        if (depFailed)
        {
            results[step.Key] = InitStepState.Skipped;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Skipped, 0, "前置步骤未完成"));
            return;
        }

        if (onlySteps is not null && !onlySteps.Contains(step.Key))
        {
            results[step.Key] = InitStepState.Completed;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Completed, 1.0, "已跳过（已就绪）"));
            return;
        }

        var sw = Stopwatch.StartNew();
        results[step.Key] = InitStepState.Running;
        progress?.Report(new InitStepProgress(step.Key, InitStepState.Running, 0, "执行中…"));

        try
        {
            var message = await RunSingleStepAsync(step.Key, progress, ct).ConfigureAwait(false);
            sw.Stop();
            results[step.Key] = InitStepState.Completed;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Completed, 1.0, message, sw.Elapsed));
        }
        catch (OperationCanceledException)
        {
            sw.Stop();
            results[step.Key] = InitStepState.Cancelled;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Cancelled, 0, "已取消", sw.Elapsed));
        }
        catch (HttpRequestException ex)
        {
            sw.Stop();
            _logger.LogWarning(ex, "初始化步骤 {Step} 网络失败", step.Key);
            results[step.Key] = InitStepState.Failed;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Failed, 0, ex.Message, sw.Elapsed));
        }
        catch (IOException ex)
        {
            sw.Stop();
            _logger.LogWarning(ex, "初始化步骤 {Step} IO 失败", step.Key);
            results[step.Key] = InitStepState.Failed;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Failed, 0, ex.Message, sw.Elapsed));
        }
        catch (InvalidOperationException ex)
        {
            sw.Stop();
            _logger.LogWarning(ex, "初始化步骤 {Step} 状态异常", step.Key);
            results[step.Key] = InitStepState.Failed;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Failed, 0, ex.Message, sw.Elapsed));
        }
        catch (Microsoft.Data.Sqlite.SqliteException ex)
        {
            sw.Stop();
            _logger.LogWarning(ex, "初始化步骤 {Step} 数据库失败", step.Key);
            results[step.Key] = InitStepState.Failed;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Failed, 0, ex.Message, sw.Elapsed));
        }
        catch (System.Text.Json.JsonException ex)
        {
            sw.Stop();
            _logger.LogWarning(ex, "初始化步骤 {Step} JSON 解析失败", step.Key);
            results[step.Key] = InitStepState.Failed;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Failed, 0, ex.Message, sw.Elapsed));
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            sw.Stop();
            _logger.LogError(ex, "初始化步骤 {Step} 失败", step.Key);
            results[step.Key] = InitStepState.Failed;
            progress?.Report(new InitStepProgress(step.Key, InitStepState.Failed, 0, $"{ex.GetType().Name}: {ex.Message}", sw.Elapsed));
        }
    }

    private async Task<string> RunSingleStepAsync(
        string key,
        IProgress<InitStepProgress>? progress,
        CancellationToken ct)
    {
        switch (key)
        {
            case "schema":
                await _schema.EnsureInitializedAsync(ct).ConfigureAwait(false);
                return "四库表结构就绪";

            case "items":
            {
                var dlProgress = new Progress<double>(p =>
                    progress?.Report(new InitStepProgress(key, InitStepState.Running, p * 0.7, $"准备 SDE 数据… {(int)(p * 100)}%")));
                var root = await _downloader.EnsureAsync(dlProgress, ct).ConfigureAwait(false);
                progress?.Report(new InitStepProgress(key, InitStepState.Running, 0.75, "写入物品目录…"));
                var count = await Task.Run(() => new SdeItemImporter(_database).Import(root, null, ct), ct).ConfigureAwait(false);
                return $"已导入 {count:N0} 条物品";
            }

            case "price_baseline":
            {
                var res = await _priceRefresh.RefreshAsync(10000002, ct).ConfigureAwait(false);
                return res.Updated > 0 ? $"已更新 {res.Updated:N0} 条基准价格" : "基准价格拉取完成（无变更或离线）";
            }

            case "industry":
                return await RefreshIndustryCostsAsync(ct).ConfigureAwait(false);

            case "blueprints":
            {
                var dlProgress = new Progress<double>(p =>
                    progress?.Report(new InitStepProgress(key, InitStepState.Running, p * 0.4, $"等待 SDE 准备… {(int)(p * 100)}%")));
                var root = await _downloader.EnsureAsync(dlProgress, ct).ConfigureAwait(false);
                progress?.Report(new InitStepProgress(key, InitStepState.Running, 0.5, "导入蓝图数据…"));
                var bp = await Task.Run(() => new SdeBlueprintImporter(_database).Import(root, null, ct), ct).ConfigureAwait(false);
                return $"已导入 {bp.Activities:N0} 条蓝图活动";
            }

            case "sde_core":
            {
                var dlProgress = new Progress<double>(p =>
                    progress?.Report(new InitStepProgress(key, InitStepState.Running, p * 0.4, $"等待 SDE 准备… {(int)(p * 100)}%")));
                var root = await _downloader.EnsureAsync(dlProgress, ct).ConfigureAwait(false);
                progress?.Report(new InitStepProgress(key, InitStepState.Running, 0.5, "导入星图与空间站…"));
                var (stations, systems) = await Task.Run(() =>
                {
                    var st = new SdeStationImporter(_database).Import(root, null, ct);
                    var map = new SdeMapImporter(_database).Import(root, null, ct);
                    return (st, map.Systems);
                }, ct).ConfigureAwait(false);
                return $"已导入 {systems:N0} 星系 / {stations:N0} 空间站";
            }

            case "implants":
            {
                var root = await _downloader.EnsureAsync(null, ct).ConfigureAwait(false);
                progress?.Report(new InitStepProgress(key, InitStepState.Running, 0.5, "导入植入体加成…"));
                var count = await Task.Run(() => new SdeDogmaImporter(_database).ImportImplants(root, ct), ct).ConfigureAwait(false);
                return $"已导入 {count:N0} 条植入体属性";
            }

            case "rigs":
            {
                var root = await _downloader.EnsureAsync(null, ct).ConfigureAwait(false);
                progress?.Report(new InitStepProgress(key, InitStepState.Running, 0.5, "导入建筑改装件…"));
                var count = await Task.Run(() => new SdeDogmaImporter(_database).ImportRigs(root, ct), ct).ConfigureAwait(false);
                return $"已导入 {count:N0} 条结构改装件";
            }

            case "icons":
                if (_icons is not null)
                {
                    // Warm up Tritanium icon (34) as lightweight connectivity check; non-critical.
                    await _icons.GetIconPathAsync(34, IconKind.Item, ct).ConfigureAwait(false);
                }

                return "图标缓存索引就绪";

            case "sde_data":
            {
                var dlProgress = new Progress<double>(p =>
                    progress?.Report(new InitStepProgress(key, InitStepState.Running, p * 0.4, $"等待 SDE 准备… {(int)(p * 100)}%")));
                var root = await _downloader.EnsureAsync(dlProgress, ct).ConfigureAwait(false);
                progress?.Report(new InitStepProgress(key, InitStepState.Running, 0.5, "导入回收配方与市场分类树…"));
                var (matRows, groupCount) = await Task.Run(() =>
                {
                    var mat = new SdeMaterialImporter(_database).Import(root, null, ct);
                    var grp = new SdeMarketGroupImporter(_database).Import(root, null, ct);
                    return (mat.Rows, grp.Groups);
                }, ct).ConfigureAwait(false);
                return $"已导入 {groupCount:N0} 市场分类 / {matRows:N0} 回收配方";
            }

            default:
                throw new InvalidOperationException($"未知初始化步骤: {key}");
        }
    }

    private async Task<string> RefreshIndustryCostsAsync(CancellationToken ct)
    {
        using var response = await _http.GetAsync(IndustrySystemsUrl, ct).ConfigureAwait(false);
        response.EnsureSuccessStatusCode();
        var json = await response.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
        var systems = JsonNode.Parse(json) as JsonArray;
        if (systems is null || systems.Count == 0)
        {
            return "未获取到星系工业指数";
        }

        var rows = 0;
        using var scope = _database.Acquire(DatabaseAlias.Ref);
        using var tx = scope.Connection.BeginTransaction();
        using var cmd = scope.CreateCommand(
            "INSERT INTO ref.industry_system_costs (solar_system_id, activity, cost_index, fetch_time) " +
            "VALUES ($sys, $act, $idx, datetime('now')) " +
            "ON CONFLICT(solar_system_id, activity) DO UPDATE SET cost_index = excluded.cost_index, fetch_time = excluded.fetch_time");
        cmd.Transaction = tx;

        var pSys = cmd.Parameters.Add("$sys", Microsoft.Data.Sqlite.SqliteType.Integer);
        var pAct = cmd.Parameters.Add("$act", Microsoft.Data.Sqlite.SqliteType.Text);
        var pIdx = cmd.Parameters.Add("$idx", Microsoft.Data.Sqlite.SqliteType.Real);

        foreach (var node in systems)
        {
            if (node is not JsonObject obj)
            {
                continue;
            }

            var sysId = obj["solar_system_id"]?.GetValue<int>() ?? 0;
            if (sysId <= 0 || obj["cost_indices"] is not JsonArray indices)
            {
                continue;
            }

            foreach (var idxNode in indices)
            {
                if (idxNode is not JsonObject idxObj)
                {
                    continue;
                }

                var activity = idxObj["activity"]?.GetValue<string>();
                var costIndex = idxObj["cost_index"]?.GetValue<double>() ?? 0.0;
                if (string.IsNullOrWhiteSpace(activity))
                {
                    continue;
                }

                pSys.Value = sysId;
                pAct.Value = activity;
                pIdx.Value = costIndex;
                cmd.ExecuteNonQuery();
                rows++;
            }
        }

        tx.Commit();
        return $"已更新 {rows:N0} 条星系工业指数";
    }

    private static long QueryTableCount(string dbPath, string tableName)
    {
        if (!File.Exists(dbPath))
        {
            return 0;
        }

        try
        {
            using var conn = new Microsoft.Data.Sqlite.SqliteConnection(
                new Microsoft.Data.Sqlite.SqliteConnectionStringBuilder
                {
                    DataSource = dbPath,
                    Mode = Microsoft.Data.Sqlite.SqliteOpenMode.ReadOnly,
                }.ToString());
            conn.Open();
            using var cmd = conn.CreateCommand();
            cmd.CommandText = $"SELECT COUNT(*) FROM {tableName}";
            var res = cmd.ExecuteScalar();
            return res is long l ? l : 0;
        }
        catch (Microsoft.Data.Sqlite.SqliteException)
        {
            return 0;
        }
    }

    private static int CountCachedIcons(string refDbPath)
    {
        try
        {
            var dir = Path.GetDirectoryName(refDbPath);
            if (string.IsNullOrWhiteSpace(dir))
            {
                return 0;
            }

            var iconsDir = Path.Combine(dir, "caches", "icons");
            return Directory.Exists(iconsDir)
                ? Directory.EnumerateFiles(iconsDir, "*.png").Count()
                : 0;
        }
        catch (IOException)
        {
            return 0;
        }
    }
}
