using Eve.Application.Ai;
using Eve.Application.Ai.Tools;
using Eve.Application.Assets;
using Eve.Application.Commands;
using Eve.Application.Esi;
using Eve.Application.Capacity;
using Eve.Application.Refining;
using Eve.Application.Icons;
using Eve.Application.Logistics;
using Eve.Application.Market;
using Eve.Domain.Market;
using Eve.Application.Orders;
using Eve.Application.Queries;
using Eve.Application.Schema;
using Eve.Application.Sde;
using Eve.Application.Security;
using Eve.Domain.Ai;
using Eve.Domain.Bom;
using Eve.Domain.Sde;
using Eve.Application.Settings;
using Eve.Desktop.Views;
using Eve.Infrastructure;
using Eve.Infrastructure.Data;
using Eve.Infrastructure.Capacity;
using Eve.Infrastructure.Refining;
using Eve.Infrastructure.Icons;
using Eve.Infrastructure.Logistics;
using Eve.Infrastructure.Logging;
using Eve.Infrastructure.Orders;
using Eve.Infrastructure.Skills;
using Eve.Infrastructure.Assets;
using Eve.Infrastructure.Ai;
using Eve.Infrastructure.Ai.Tools;
using Eve.Infrastructure.Bom;
using Eve.Infrastructure.Ai.Tools.Sources;
using Eve.Infrastructure.Analytics;
using Eve.Infrastructure.Commands;
using Eve.Infrastructure.Esi;
using Eve.Infrastructure.Queries;
using Eve.Infrastructure.Market;
using Eve.Infrastructure.Schema;
using Eve.Infrastructure.Sde;
using Eve.Infrastructure.Security;
using Eve.Infrastructure.Settings;
using Eve.Kernel;
using Eve.Presentation.Shell;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;

namespace Eve.Desktop.Composition;

/// <summary>
/// 组合根：构造函数注入，不用服务定位器（架构文档 §4.5）。
/// 只有 Desktop 引用全部项目，其余层按 §3 的方向单向依赖。
/// </summary>
internal sealed class AppServices : IDisposable
{
    private readonly ServiceProvider _provider;

    private AppServices(ServiceProvider provider, AppPaths paths, ILogger logger)
    {
        _provider = provider;
        Paths = paths;
        Logger = logger;
    }

    public AppPaths Paths { get; }

    public ILogger Logger { get; }

    /// <summary>读出已授权角色 id；任何失败都返回空集合。</summary>
    /// <remarks>
    /// 放在容器构建之后调用，避免为了读一次令牌又建一个 <c>ServiceProvider</c>
    /// （那会造出第二套单例，包括第二个 EveDatabase）。
    /// </remarks>
    private static IReadOnlyList<int> LoadAuthorizedCharacters(
        IServiceProvider provider,
        DatabaseReadiness readiness,
        ILogger? logger)
    {
        if (!readiness.AllPresent)
        {
            return [];
        }

        try
        {
            var store = provider.GetService<IEsiTokenStore>();
            if (store is null)
            {
                return [];
            }

            var ids = store.ListAsync().GetAwaiter().GetResult()
                .Select(t => t.CharacterId)
                .ToArray();
            logger?.LogInformation("ESI 已授权角色 {Count} 个", ids.Length);
            return ids;
        }
        catch (InvalidOperationException ex)
        {
            logger?.LogWarning(ex, "读取 ESI 令牌失败，资产同步不可用");
            return [];
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            // A database that is missing, locked or not yet migrated must not take the
            // whole shell down. It used to: this ran during container construction, so a
            // SqliteException surfaced as "no window at all" rather than a status line.
            // Authorised characters are only needed by ESI sync; every other page reads
            // local data and can start without them.
            logger?.LogWarning(ex, "令牌库不可读，按未授权启动");
            return [];
        }
        catch (Eve.Application.Esi.EsiAuthException ex)
        {
            logger?.LogWarning(ex, "解密 ESI 令牌失败，资产同步不可用");
            return [];
        }
    }

    public static AppServices Create(string? initialPageKey = null)
    {
        var paths = AppPaths.Resolve();
        paths.EnsureCreated();

        var databasePaths = new EveDatabasePaths(
            Ref: Path.Combine(paths.DatabaseDirectory, "reference.db"),
            Market: Path.Combine(paths.DatabaseDirectory, "market.db"),
            User: Path.Combine(paths.DatabaseDirectory, "user.db"),
            Blueprint: Path.Combine(paths.DatabaseDirectory, "blueprint.db"));

        var services = new ServiceCollection();
        services.AddSingleton(paths);
        services.AddSingleton(databasePaths);
        services.AddSingleton(sp => new EveDatabase(sp.GetRequiredService<EveDatabasePaths>()));
        services.AddSingleton<IItemQuery, SqliteItemQuery>();
        services.AddSingleton<IMarketPriceQuery, SqliteMarketPriceQuery>();
        services.AddSingleton<IBlueprintQuery, SqliteBlueprintQuery>();
        services.AddSingleton<IPlanQuery, SqlitePlanQuery>();
        services.AddSingleton<IPlanRepository, SqlitePlanRepository>();
        services.AddSingleton<ITableLayoutStore, JsonTableLayoutStore>();
        services.AddSingleton<IAppSettingsStore, JsonAppSettingsStore>();
        services.AddSingleton<IInventoryQuery, SqliteInventoryQuery>();
        services.AddSingleton<IPlannedUsageQuery, SqlitePlannedUsageQuery>();
        services.AddSingleton<IMarketValuationQuery, SqliteMarketValuationQuery>();
        services.AddSingleton<IBlueprintLibraryQuery, SqliteBlueprintLibraryQuery>();
        services.AddSingleton<IBlueprintEconomicsQuery, SqliteBlueprintEconomicsQuery>();
        services.AddSingleton<INameAppraisalQuery, SqliteNameAppraisalQuery>();
        services.AddSingleton<IAssetSnapshotQuery, SqliteAssetSnapshotQuery>();
        services.AddSingleton<IArbitrageQuery, SqliteArbitrageQuery>();
        services.AddSingleton<IPriceHistoryQuery, SqlitePriceHistoryQuery>();
        services.AddSingleton<IStartableQuery, StartableQuery>();
        services.AddSingleton<IProcurementQuery, SqliteProcurementQuery>();
        services.AddSingleton<IStalePlanProfitQuery, SqliteStalePlanProfitQuery>();

        // Cart lives in its own JSON file (v1 layout), not in the database: it is scratch
        // state that should survive a database rebuild.
        services.AddSingleton<ITradeCartStore>(_ => new JsonTradeCartStore(
            Path.Combine(paths.DataRoot, "data", "trade_cart.json")));
        // 科研成本要吃建筑加成与真实税率，因此要拿到机库配置与设置。
        services.AddSingleton<IResearchCostQuery>(sp => new SqliteResearchCostQuery(
            sp.GetRequiredService<EveDatabase>(),
            sp.GetService<IHangarConfigService>(),
            sp.GetService<IAppSettingsStore>()));
        services.AddSingleton<IMarketChainQuery, SqliteMarketChainQuery>();
        services.AddSingleton<IMarketIndexService, SqliteMarketIndexService>();
        services.AddSingleton<IPriceRefreshService, EsiPriceRefreshService>();
        services.AddSingleton<IPriceHistoryRefreshService, EsiHistoryRefreshService>();
        services.AddSingleton<IContractRefreshService, EsiContractRefreshService>();

        // 合同物品明细：先拉 ESI，再事务写入 contract_items 并回填 items_fetched_at。
        // 拉取与写入拆开注册 —— 补齐逻辑（该问谁、404 怎么算、失败要不要重试）
        // 不依赖网络，因此可以用夹具单独验证。
        services.AddSingleton<Eve.Application.Market.IContractItemSource>(sp =>
            new Eve.Infrastructure.Market.EsiContractItemSource(
                sp.GetRequiredService<HttpClient>()));
        services.AddSingleton<Eve.Application.Market.IContractItemsFiller>(sp =>
            new Eve.Infrastructure.Market.SqliteContractItemsFiller(
                sp.GetRequiredService<EveDatabase>(),
                sp.GetRequiredService<Eve.Application.Market.IContractItemSource>()));
        services.AddSingleton<IMoverQuery, SqliteMoverQuery>();
        services.AddSingleton<IBlueprintSyncCommand, SqliteBlueprintSyncCommand>();
        // The edit command depends on the recalculation query, which in turn needs the
        // character config for fee rates. Registering the command without its
        // dependencies made the whole app fail at startup -- ValidateOnBuild catches it,
        // but only when the app is actually run.
        services.AddSingleton<IBlueprintReader, SqliteBlueprintReader>();
        services.AddSingleton<CharConfigReader>(_ => new CharConfigReader(
            Path.Combine(paths.DataRoot, "data", "char_config.json")));
        // 计划重算要吃建筑的材料减免，因此需要机库配置与设置。
        services.AddSingleton<IPlanRecalcQuery>(sp => new SqlitePlanRecalcQuery(
            sp.GetRequiredService<EveDatabase>(),
            sp.GetRequiredService<IBlueprintReader>(),
            sp.GetRequiredService<IMarketPriceQuery>(),
            sp.GetService<CharConfigReader>(),
            sp.GetService<IHangarConfigService>(),
            sp.GetService<IAppSettingsStore>()));
        services.AddSingleton<IPlanEditCommand, SqlitePlanEditCommand>();
        services.AddSingleton<IBlueprintPasteQuery, SqliteBlueprintPasteQuery>();
        services.AddSingleton<IOrderImportService>(sp => new SqliteOrderImportService(
            sp.GetRequiredService<EveDatabase>(),
            Path.Combine(paths.DataRoot, "data", "esi_orders_synced_at.txt")));
        services.AddSingleton<IInventoryCommand, SqliteInventoryCommand>();
        services.AddSingleton<IInventoryImportService, SqliteInventoryImportService>();
        services.AddSingleton<IBlueprintEditCommand, SqliteBlueprintEditCommand>();
        services.AddSingleton<IHubPriceQuery, SqliteHubPriceQuery>();
        services.AddSingleton<Eve.Domain.Planning.IRecipeSource, SqliteRecipeSource>();
        services.AddSingleton<IRefineQuery, SqliteRefineQuery>();
        services.AddSingleton<IOpenOrderQuery, SqliteOpenOrderQuery>();

        // 机库工业配置：建筑加成、改装件与真实税率。
        // 取代此前写死的 FormulaConstants.FacilityTaxNpc —— 那个常量只对 NPC 空间站成立，
        // 用建筑的人每一笔成本与利润都算错了。
        services.AddSingleton<IHangarConfigService, SqliteHangarConfigService>();

        // 母项递归拆解：先预览「会生成哪些子计划」，确认后再单事务写入。
        services.AddSingleton<Eve.Application.Commands.IPlanDecomposePreviewQuery>(sp =>
            new Eve.Infrastructure.Commands.SqlitePlanDecomposePreviewQuery(
                sp.GetRequiredService<EveDatabase>(),
                sp.GetRequiredService<Eve.Application.Queries.IBlueprintQuery>()));
        services.AddSingleton<Eve.Application.Commands.IPlanDecomposeCommand>(sp =>
            new Eve.Infrastructure.Commands.SqlitePlanDecomposeCommand(
                sp.GetRequiredService<EveDatabase>(),
                sp.GetRequiredService<Eve.Application.Commands.IPlanDecomposePreviewQuery>()));

        // 改装件目录：机库设置窗用它把 type_id 变成名字与加成。
        services.AddSingleton<Eve.Application.Rigs.IRigBonusQuery>(sp =>
            new Eve.Infrastructure.Rigs.SqliteRigBonusQuery(sp.GetRequiredService<EveDatabase>()));

        // 可制造品评分：全市场 4,800 张制造蓝图，实测 1.6 秒扫完。
        services.AddSingleton<IScoringQuery>(sp => new SqliteScoringQuery(
            sp.GetRequiredService<EveDatabase>(),
            sp.GetService<IHangarConfigService>(),
            sp.GetService<IAppSettingsStore>()));

        // 精炼产率来源：角色技能 + 机库建筑。估价页的「人物/场地」下拉靠它。
        services.AddSingleton<IRefineYieldQuery>(sp => new SqliteRefineYieldQuery(
            sp.GetService<CharConfigReader>(),
            sp.GetService<IHangarConfigService>()));

        // 产线容量：制造/科研/反应三类上限由技能决定，占用来自 production_plans。
        services.AddSingleton<ICharCapacityQuery>(sp => new SqliteCharCapacityQuery(
            sp.GetRequiredService<EveDatabase>(),
            sp.GetService<CharConfigReader>()));
        services.AddSingleton<IMarketSuggestionQuery, SqliteMarketSuggestionQuery>();

        // 星门图 BFS：建图 65 ms，之后走内存。合同页的运输跳数靠它。
        services.AddSingleton<ILogisticsService, SqliteLogisticsService>();

        // 图标是装饰性资源：共用 HttpClient、按需下载、失败静默。
        services.AddSingleton(new HttpClient { Timeout = TimeSpan.FromSeconds(15) });
        services.AddSingleton<IIconCacheService>(sp => new IconCacheService(
            Eve.Infrastructure.AppPaths.Resolve(),
            sp.GetRequiredService<HttpClient>()));
        services.AddSingleton<IPlanExecutionCommand, SqlitePlanExecutionCommand>();
        services.AddSingleton<IWatchlistQuery, SqliteWatchlistQuery>();
        // 合同查询要吃物流服务：运输合同要显示跳数与每跳收益。
        services.AddSingleton<IContractQuery>(sp => new SqliteContractQuery(
            sp.GetRequiredService<EveDatabase>(),
            sp.GetService<ILogisticsService>()));
        services.AddSingleton<IWatchlistRepository, SqliteWatchlistRepository>();

        // 单实例锁：user.db 是唯一可写的库，两个进程同时开着会丢更新
        // （A 读 100、B 读 100、A 写 90、B 写 95 —— 用户只会发现数据莫名其妙不对）。
        services.AddSingleton<ISingleInstanceLock>(_ => new FileSingleInstanceLock(paths.DataRoot));
        services.AddSingleton<ISchemaVersionCheck, SqliteSchemaVersionCheck>();
        services.AddSingleton<ISchemaInitializer, SqliteSchemaInitializer>();
        services.AddSingleton<Eve.Application.IChangeFeed, Eve.Infrastructure.ChangeFeed>();
        services.AddSingleton<IHangarConfigRepository, SqliteHangarConfigRepository>();
        services.AddSingleton<ILineCapacityQuery, SqliteLineCapacityQuery>();
        services.AddSingleton<Eve.Presentation.Services.IDialogService, Eve.Desktop.Services.AvaloniaDialogService>();
        services.AddSingleton<SqliteBlueprintReader>();
        // **接口也要注册**：SqliteMarketChainQuery 的构造函数要 IBlueprintReader，
        // 只注册具体类会让它在 ValidateOnBuild 时抛 —— 而 ValidateOnBuild 的抛出
        // 表现为「点开程序闪一下就没窗口」，没有日志也没有弹窗。
        // 用工厂转发到上面那个单例，不要写成 AddSingleton<IBlueprintReader, SqliteBlueprintReader>()
        // —— 那会造出第二个实例（多一条 EveDatabase 引用），两份读者迟早不一致。
        services.AddSingleton<Eve.Domain.Bom.IBlueprintReader>(
            sp => sp.GetRequiredService<SqliteBlueprintReader>());

        // ── AI 章节 ──
        // 六个工具来源覆盖 15 个工具。按「依赖缺失就不注册」的原则，
        // 这里只在数据库就绪时注册 —— 否则模型会看到一堆永远返回空结果的工具。
        services.AddSingleton<IAiToolSource>(sp => new InventoryToolSource(
            sp.GetRequiredService<IInventoryQuery>(),
            sp.GetRequiredService<IItemQuery>()));
        services.AddSingleton<IAiToolSource>(sp => new MarketToolSource(
            sp.GetRequiredService<IMarketPriceQuery>(),
            sp.GetRequiredService<IItemQuery>(),
            sp.GetRequiredService<IPriceHistoryQuery>(),
            sp.GetRequiredService<IMarketChainQuery>()));
        services.AddSingleton<IAiToolSource>(sp => new BlueprintToolSource(
            sp.GetRequiredService<IBlueprintQuery>(),
            sp.GetRequiredService<IItemQuery>(),
            sp.GetRequiredService<SqliteBlueprintReader>(),
            sp.GetRequiredService<IInventoryQuery>()));
        services.AddSingleton<IAiToolSource>(sp => new PlanToolSource(
            sp.GetRequiredService<IPlanQuery>()));
        services.AddSingleton<IAiToolSource>(sp => new AnalyticsToolSource(
            sp.GetRequiredService<IInventoryQuery>(),
            sp.GetRequiredService<IMarketPriceQuery>(),
            sp.GetRequiredService<IItemQuery>(),
            sp.GetRequiredService<IStartableQuery>(),
            sp.GetRequiredService<IBlueprintEconomicsQuery>(),
            sp.GetRequiredService<IBlueprintLibraryQuery>(),
            sp.GetRequiredService<IResearchCostQuery>(),
            sp.GetRequiredService<IAppSettingsStore>()));

        services.AddSingleton<IMarketSnapshotClock, SqliteMarketSnapshotClock>();
        services.AddSingleton<IAiToolRegistry, AiToolRegistry>();

        // IAiClient 依赖运行期配置，用工厂按当前设置构造 ——
        // 用户改了 Key 之后不必重启程序。
        services.AddSingleton<IAiClient>(sp =>
        {
            var settings = sp.GetRequiredService<IAppSettingsStore>().Load();
            // 以领域层的 Default 为基底，只覆盖用户在设置页填的三项 ——
            // MaxTokens/Timeout/计价参数都用 Default（那些默认值各有其由来，
            // 比如 DefaultMaxTokens=4000 是因为工具调用会先烧掉一大截预算）。
            return new OpenAiCompatibleClient(
                sp.GetRequiredService<HttpClient>(),
                AiConfig.Default with
                {
                    BaseUrl = settings.AiBaseUrl ?? AiConfig.DefaultBaseUrl,
                    Model = settings.AiModel ?? string.Empty,
                    ApiKey = settings.AiApiKey ?? string.Empty,
                });
        });
        services.AddSingleton<IAiChatService, AiChatService>();
        services.AddSingleton<IClock, SystemClock>();

        // ── ESI 全套 ──
        // 公共客户端只需 client id（PKCE 替代 secret）。没配置时下游会给出
        // 「需要先授权」的提示，而不是发一个注定失败的请求。
        services.AddSingleton(_ => new EsiClientCredentials(
            Environment.GetEnvironmentVariable("EVE_ESI_CLIENT_ID") ?? string.Empty));
        services.AddSingleton<IEsiOAuth>(sp => new EsiOAuthClient(
            sp.GetRequiredService<HttpClient>(),
            new EsiOAuthOptions(sp.GetRequiredService<EsiClientCredentials>().ClientId)));
        services.AddSingleton<IEsiApi>(sp => new EsiApiClient(sp.GetRequiredService<HttpClient>()));
        // SqliteEsiTokenStore 依赖 ISecretProtector —— 漏注册的话 ValidateOnBuild
        // 会在启动时直接抛，整个程序打不开（不是「功能不可用」而是「起不来」）。
        services.AddSingleton<ISecretProtector, DpapiSecretProtector>();
        services.AddSingleton<IEsiTokenStore, SqliteEsiTokenStore>();
        services.AddSingleton<IEsiSessionDependencies, EsiSessionTokenAdapter>();
        services.AddSingleton<IEsiSession, EsiSession>();
        services.AddSingleton<IAssetSyncService, AssetSyncService>();
        services.AddSingleton<ICorpAssetSyncService, CorpAssetSyncService>();
        services.AddSingleton<ICharacterSkillSyncService, EsiCharacterSkillSyncService>();
        services.AddSingleton<IEsiLoginOptionsFactory, EsiLoginOptionsFactory>();

        // ── SDE 静态数据 ──
        // 112 MB 的下载 + 解压，超时必须给足；独立构造 HttpClient，避免污染公共 15s 单例。
        services.AddSingleton<ISdeDownloader>(_ => new SdeDownloader(
            new HttpClient { Timeout = TimeSpan.FromMinutes(10) },
            Path.Combine(paths.DatabaseDirectory, "sde"),
            ownsHttpClient: true));
        services.AddSingleton<ISdeImportService, SdeImportService>();
        services.AddSingleton<IInitPipelineService, InitPipelineService>();
        // EsiLoginFlow 需要每次按当前设置造 options，所以用工厂解析而不是注入固定实例。
        services.AddSingleton<IEsiLoginFlow>(sp => new EsiLoginFlow(
            sp.GetRequiredService<IEsiLoginOptionsFactory>().Create(),
            sp.GetRequiredService<IEsiOAuth>()));
        services.AddLogging(builder =>
        {
            builder.SetMinimumLevel(LogLevel.Debug);
            builder.AddProvider(new FileLoggerProvider(paths));
        });
        var environmentLines = EnvironmentReport.Build(paths);

        // 数据库缺失时页面仍然要能起来：这里按「四库是否齐」决定传实例还是 null，
        // 由页面把原因显示出来，而不是让整个程序打不开。
        // 实例从容器取，不要手动 new —— 手动 new 会造出第二个 EveDatabase（第二条连接缓存）。
        var readiness = DatabaseReadiness.Inspect(databasePaths);

        // 在容器建好之后、构造任何页面之前，把 user 库的索引补齐 —— 首屏查询就能用上。
        // user 是唯一可写的库，所以索引只能加在这里（ref/mkt/bp 只读，
        // 且下次 SDE 导入会把表重建掉）。
        //
        // 刻意**不**在这里 BuildServiceProvider()：那会造出第二个容器与第二条
        // EveDatabase 连接缓存。改为注册一个启动钩子，由 App 在拿到 provider 后调用。
        services.AddSingleton<IUserDataBackup, SqliteUserDataBackup>();
        services.AddSingleton(new StartupTasks(readiness.AllPresent, databasePaths.User, paths.DataRoot));

        services.AddSingleton(sp =>
        {
            // **在构造任何页面之前**补索引：首屏查询就能用上。
            // 这里拿到的是真正的容器（sp），不是另建一个。
            sp.GetRequiredService<StartupTasks>().Run(sp);

            // 图标控件是视图层的叶子组件，没有自己的 DI 作用域；
            // 在这里把服务交过去，是唯一一处「视图层读静态」的地方。
            Eve.Desktop.Controls.TypeIcon.Cache = sp.GetService<IIconCacheService>();

            var authorizedChars = LoadAuthorizedCharacters(sp, readiness, sp.GetService<ILogger<MainWindow>>());

            return new MainWindowViewModel(
            Navigation.Build(
                environmentLines,
                sp.GetRequiredService<IItemQuery>(),
                sp.GetRequiredService<IPlanQuery>(),
                sp.GetRequiredService<IPlanRepository>(),
                sp.GetRequiredService<ITableLayoutStore>(),
                sp.GetRequiredService<IInventoryQuery>(),
                // 角色来自令牌仓储（解密后的）。读失败就当空 —— 库存页仍能显示手工数据。
                authorizedChars,
                sp.GetRequiredService<IPlannedUsageQuery>(),
                sp.GetRequiredService<IMarketValuationQuery>(),
                sp.GetRequiredService<IBlueprintLibraryQuery>(),
                sp.GetRequiredService<IBlueprintEconomicsQuery>(),
                sp.GetRequiredService<IAssetSyncService>(),
                sp.GetService<IAppSettingsStore>(),
                sp.GetService<IEsiLoginFlow>(),
                sp.GetRequiredService<IEsiTokenStore>(),
                sp.GetService<IEsiLoginOptionsFactory>(),
                sp.GetService<ISdeImportService>(),
                sp.GetRequiredService<INameAppraisalQuery>(),
                sp.GetRequiredService<IAssetSnapshotQuery>(),
                sp.GetRequiredService<IArbitrageQuery>(),
                sp.GetRequiredService<IMarketChainQuery>(),
                sp.GetService<IAiChatService>(),
                sp.GetService<IAppSettingsStore>(),
                sp.GetService<IPriceRefreshService>(),
                sp.GetService<IInventoryCommand>(),
                sp.GetService<IInventoryImportService>(),
                sp.GetService<IHubPriceQuery>(),
                sp.GetService<Eve.Domain.Planning.IRecipeSource>(),
                sp.GetService<IMarketPriceQuery>(),
                sp.GetService<IRefineQuery>(),
                sp.GetService<IOpenOrderQuery>(),
                sp.GetService<IPlanExecutionCommand>(),
                sp.GetRequiredService<IWatchlistQuery>(),
                sp.GetRequiredService<IWatchlistRepository>(),
                sp.GetRequiredService<IContractQuery>(),
                sp.GetRequiredService<IStartableQuery>(),
                sp.GetRequiredService<IProcurementQuery>(),
                sp.GetService<ITradeCartStore>(),
                sp.GetService<IPriceHistoryQuery>(),
                sp.GetService<IStalePlanProfitQuery>(),
                sp.GetService<IPriceHistoryRefreshService>(),
                sp.GetService<IContractRefreshService>(),
                sp.GetService<IMoverQuery>(),
                sp.GetService<IOrderImportService>(),
                sp.GetService<IBlueprintPasteQuery>(),
                sp.GetService<IBlueprintSyncCommand>(),
                sp.GetService<IPlanEditCommand>(),
                sp.GetService<ICharCapacityQuery>(),
                sp.GetService<IRefineYieldQuery>(),
                sp.GetService<IHangarConfigService>(),
                sp.GetService<Eve.Application.Rigs.IRigBonusQuery>(),
                sp.GetService<Eve.Application.Commands.IPlanDecomposePreviewQuery>(),
                sp.GetService<Eve.Application.Commands.IPlanDecomposeCommand>(),
                sp.GetService<Eve.Application.Market.IContractItemsFiller>(),
                sp.GetService<Eve.Application.IChangeFeed>(),
                sp.GetService<IScoringQuery>(),
                sp.GetService<Eve.Presentation.Services.IDialogService>(),
                sp.GetService<IMarketIndexService>(),
                sp.GetService<IHangarConfigRepository>(),
                sp.GetService<IResearchCostQuery>()),
                initialPageKey,
                sp.GetService<IMarketSnapshotClock>(),
                // AI 助手与环境配置不再是导航页：前者是右侧浮层，后三者是底部按钮。
                // v1 同样把它们放在外壳上 —— 在蓝图上问 AI 时不该先离开蓝图。
                new Eve.Presentation.Chat.ChatViewModel(
                    sp.GetService<IAiChatService>(), sp.GetService<IAppSettingsStore>()),
                new Eve.Presentation.Settings.SettingsViewModel(
                    sp.GetService<IAppSettingsStore>(),
                    sp.GetService<IEsiLoginFlow>(),
                    sp.GetService<IEsiTokenStore>(),
                    sp.GetService<IEsiLoginOptionsFactory>(),
                    sp.GetService<ISdeImportService>(),
                    sp.GetService<IPriceRefreshService>(),
                    sp.GetService<IPriceHistoryRefreshService>(),
                    sp.GetService<IContractRefreshService>(),
                    sp.GetService<IOrderImportService>(),
                    sp.GetService<Eve.Presentation.Services.IDialogService>(),
                    sp.GetService<IInitPipelineService>()),
                new Eve.Presentation.Dialogs.HangarManagerViewModel(
                    sp.GetService<IHangarConfigRepository>()),
                new Eve.Presentation.Dialogs.CharacterManagerViewModel(
                    sp.GetService<IEsiTokenStore>(),
                    sp.GetService<ICharacterSkillSyncService>(),
                    sp.GetService<IEsiLoginFlow>(),
                    sp.GetService<IEsiLoginOptionsFactory>(),
                    sp.GetService<ILineCapacityQuery>()),
                sp.GetService<IPriceRefreshService>(),
                sp.GetService<IAppSettingsStore>(),
                authorizedChars.Count,
                sp.GetService<Eve.Presentation.Services.IDialogService>(),
                sp.GetService<Eve.Application.IChangeFeed>());
        });
        services.AddSingleton(sp => new MainWindow { DataContext = sp.GetRequiredService<MainWindowViewModel>() });

        var provider = services.BuildServiceProvider(new ServiceProviderOptions
        {
            ValidateOnBuild = true,
            ValidateScopes = true,
        });

        var logger = provider.GetRequiredService<ILoggerFactory>().CreateLogger("Eve.Startup");
        logger.LogInformation("启动 EveMerchant，数据目录 {DataRoot}", paths.DataRoot);

        // 启动自检：数据库缺失不是致命错误（首次运行或还没导入数据），但必须在日志里
        // 留下明确线索，否则界面空着会让人以为程序坏了。
        if (readiness.AllPresent)
        {
            logger.LogInformation(
                "四个数据库就绪：ref={RefSize} mkt={MarketSize} user={UserSize} bp={BlueprintSize} 字节",
                readiness.Ref.SizeBytes,
                readiness.Market.SizeBytes,
                readiness.User.SizeBytes,
                readiness.Blueprint.SizeBytes);

            // **schema 版本自检**：版本不对时程序能正常启动，但会在某个页面查询时
            // 抛 no such column，而那个错误完全不指向「你的库版本不对」。
            // 在这里把版本差异明确写进日志，比让用户对着 no such column 猜有用得多。
            //
            // 只报告不迁移：迁移是写操作，必须先有备份，而备份与迁移链尚未实现。
            var schemaIssues = provider
                .GetRequiredService<ISchemaVersionCheck>()
                .Check()
                .Where(status => status.State != SchemaState.Match)
                .ToList();

            foreach (var issue in schemaIssues)
            {
                logger.LogWarning(
                    "数据库 {Alias} 的 schema 版本不匹配：实际 {Actual}，本程序要求 {Expected}（{State}）。"
                    + "相关页面查询可能报 no such column。",
                    issue.Alias,
                    issue.ActualVersion,
                    issue.ExpectedVersion,
                    issue.State);
            }
        }
        else
        {
            logger.LogWarning(
                "数据库缺失：{Missing}（目录 {DatabaseDirectory}）。界面可启动，但依赖数据的页面会为空。",
                string.Join(", ", readiness.MissingAliases),
                paths.DatabaseDirectory);
        }

        return new AppServices(provider, paths, logger);
    }

    public MainWindow CreateMainWindow() => _provider.GetRequiredService<MainWindow>();

    public void EnsureSchemasInitialized()
        => _provider.GetRequiredService<ISchemaInitializer>().EnsureInitializedAsync().GetAwaiter().GetResult();

    public BootstrapReadiness CheckDataReadiness()
        => DatabaseReadiness.InspectContent(_provider.GetRequiredService<EveDatabasePaths>());

    public Eve.Presentation.Dialogs.InitWizardViewModel CreateInitWizardViewModel(bool autoMode)
        => new(_provider.GetRequiredService<IInitPipelineService>(), autoMode, Paths.LogsDirectory);

    public void Dispose()
    {
        Logger.LogInformation("退出 EveMerchant");
        _provider.Dispose();
    }

    /// <summary>Whether an exception came from the SQLite provider.</summary>
    /// <param name="exception">Exception to inspect.</param>
    /// <returns>True when it originated in Microsoft.Data.Sqlite.</returns>
    /// <remarks>
    /// Matched by namespace rather than by type: Desktop must not reference
    /// Microsoft.Data.Sqlite (the layering guard enforces it), and a swallowed database
    /// failure is only acceptable while it is still recognisable as one.
    /// </remarks>
    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}
