using Eve.Application.Assets;
using Eve.Application.Commands;
using Eve.Application.Esi;
using Eve.Application.Queries;
using Eve.Application.Sde;
using Eve.Application.Settings;
using Eve.Presentation.Blueprints;
using Eve.Presentation.Inventory;
using Eve.Presentation.Items;
using Eve.Application.Ai;
using Eve.Application.Market;
using Eve.Domain.Market;
using Eve.Application.Orders;
using Eve.Presentation.Assets;
using Eve.Presentation.Chain;
using Eve.Presentation.Chat;
using Eve.Presentation.Market;
using Eve.Presentation.Plans;
using Eve.Presentation.Procurement;
using Eve.Presentation.Cart;
using Eve.Presentation.Pulse;
using Eve.Presentation.Startable;
using Eve.Presentation.Contracts;
using Eve.Presentation.Watchlist;
using Eve.Presentation.Pricing;
using Eve.Presentation.Settings;
using Eve.Presentation.Shell;

namespace Eve.Desktop.Composition;

/// <summary>十个导航页：物品查询 / 估价 / 市场贸易 / 工业计划 / 蓝图库 / 库存 / 资产 / 传导链 / AI 助手 / 设置。</summary>
/// <remarks>
/// 「表格 spike」页已删除（用户 2026-12-08 裁定）：它是 P0 阶段评估 DataGrid 承载能力的临时页，
/// 20 列 × 5000 行、行内编辑、表头右键切列等结论已固化进各真实页面与 DataGridTheme，
/// 保留一个开发页占着导航一格只会让用户困惑。
/// </remarks>
internal static class Navigation
{
    public static IReadOnlyList<NavigationItem> Build(
        IReadOnlyList<string> environmentLines,
        IItemQuery? itemQuery,
        IPlanQuery? planQuery,
        IPlanRepository? planRepository,
        ITableLayoutStore? layoutStore,
        IInventoryQuery? inventoryQuery,
        IReadOnlyList<int> authorizedCharacters,
        IPlannedUsageQuery? plannedUsageQuery,
        IMarketValuationQuery? marketValuationQuery,
        IBlueprintLibraryQuery? blueprintLibraryQuery,
        IBlueprintEconomicsQuery? blueprintEconomicsQuery,
        IAssetSyncService? assetSync,
        IAppSettingsStore? appSettings,
        IEsiLoginFlow? esiLogin,
        IEsiTokenStore? esiTokens,
        IEsiLoginOptionsFactory? esiOptionsFactory,
        ISdeImportService? sdeImport,
        INameAppraisalQuery? nameAppraisal,
        IAssetSnapshotQuery? assetSnapshots,
        IArbitrageQuery? arbitrage,
        IMarketChainQuery? chain,
        IAiChatService? aiChat,
        IAppSettingsStore? settingsStore,
        IPriceRefreshService? prices,
        IInventoryCommand? inventoryCommand,
        IInventoryImportService? inventoryImport,
        IHubPriceQuery? hubPriceQuery,
        Eve.Domain.Planning.IRecipeSource? recipeSource,
        IMarketPriceQuery? marketPriceQuery,
        IRefineQuery? refineQuery,
        IOpenOrderQuery? openOrderQuery,
        IPlanExecutionCommand? planExecution,
        IWatchlistQuery? watchlistQuery,
        IWatchlistRepository? watchlistRepository,
        IContractQuery? contractQuery,
        IStartableQuery? startableQuery,
        IProcurementQuery? procurementQuery,
        ITradeCartStore? tradeCart,
        IPriceHistoryQuery? priceHistory,
        IStalePlanProfitQuery? staleProfits,
        IPriceHistoryRefreshService? priceHistoryRefresh = null,
        IContractRefreshService? contractRefresh = null,
        IMoverQuery? moverQuery = null,
        IOrderImportService? orderImport = null,
        IBlueprintPasteQuery? pasteQuery = null,
        IBlueprintSyncCommand? blueprintSync = null,
        IPlanEditCommand? planEditCommand = null,
        Eve.Application.Capacity.ICharCapacityQuery? charCapacity = null,
        Eve.Application.Refining.IRefineYieldQuery? refineYields = null,
        Eve.Application.Settings.IHangarConfigService? hangars = null,
        Eve.Application.Rigs.IRigBonusQuery? rigs = null,
        Eve.Application.Commands.IPlanDecomposePreviewQuery? decomposePreview = null,
        Eve.Application.Commands.IPlanDecomposeCommand? decompose = null,
        Eve.Application.Market.IContractItemsFiller? contractItemsFiller = null) =>
    [
        // v1 的 NAV_TREE 是七页。子页（购物车 / 蓝图库 / 资产 / 大盘 / 传导链）在 v1 里是
        // 父页上的按钮或页签，不是顶层导航项；这里用 TabHostViewModel 把外壳换回去，
        // 子页各自的视图与视图模型一行不改。
        new NavigationItem(
            "query",
            "物品查询",
            "◇",
            "物品检索与型号树：比价 / 制造材料 / 精炼产物 / 我的挂单 / 传导链。",
            new TabHostViewModel(
                new PageTab(
                    "物品查询",
                    new ItemBrowserViewModel(
                        itemQuery, hubPriceQuery, recipeSource, marketPriceQuery, refineQuery, openOrderQuery,
                        capacity: charCapacity),
                    () => { }),
                new PageTab(
                    "传导链",
                    new ChainViewModel(chain),
                    () => { }))),
        new NavigationItem(
            "estimate",
            "估价",
            "≈",
            "复制物品列表后估价，价格可信度三态在此展示。",
            new PricingViewModel(nameAppraisal, refineYields)),
        // v1 的工业制造是一页多视图，不是多个导航项：在数据视图筛好的条件，
        // 切到甘特图仍然有效。拆成多页会丢掉这层关联。
        new NavigationItem(
            "industry",
            "工业制造",
            "▤",
            "一页四视图：数据视图（20 列计划表）/ 甘特图 / 可开工 / 采购助手。",
            new IndustryViewModel(
                new PlanTableViewModel(
                    planQuery, planRepository, layoutStore, planExecution, staleProfits, planEditCommand,
                    decomposePreview, decompose),
                new GanttViewModel(planQuery),
                new StartableViewModel(startableQuery, inventoryQuery),
                new ProcurementViewModel(procurementQuery),
                settingsStore,
                hangars,
                rigs,
                charCapacity,
                planQuery,
                planExecution)),
        new NavigationItem(
            "trade",
            "市场贸易",
            "⇄",
            "跨星域套利扫描与购物车。",
            new TabHostViewModel(
                new PageTab("套利扫描", new MarketViewModel(arbitrage), () => { }),
                new PageTab("购物车", new CartViewModel(tradeCart), () => { }))),
        new NavigationItem(
            "watchlist",
            "市场监控",
            "◭",
            "关注列表与市场大盘：涨跌追踪、买卖价预警、趋势判定。",
            new TabHostViewModel(
                new PageTab(
                    "关注列表",
                    new WatchlistViewModel(watchlistQuery, watchlistRepository),
                    () => { }),
                new PageTab(
                    "市场大盘",
                    new PulseViewModel(priceHistory, itemQuery, moverQuery),
                    () => { }))),
        new NavigationItem(
            "contract",
            "合同市场",
            "◫",
            "合同捡漏：内容物市价 vs 标价，含可信度三态。",
            new ContractViewModel(contractQuery, contractItemsFiller)),
        new NavigationItem(
            "storage",
            "仓库管理",
            "▣",
            "机库库存 / 蓝图库 / 资产快照。",
            new TabHostViewModel(
                new PageTab(
                    "机库库存",
                    new InventoryViewModel(
                        inventoryQuery,
                        plannedUsageQuery,
                        marketValuationQuery,
                        assetSync,
                        inventoryCommand,
                        inventoryImport)
                    {
                        AuthorizedCharacters = authorizedCharacters,
                    },
                    () => { }),
                new PageTab(
                    "蓝图库",
                    new BlueprintLibraryViewModel(
                        blueprintLibraryQuery, blueprintEconomicsQuery, pasteQuery, blueprintSync,
                        settingsStore: settingsStore),
                    () => { }),
                new PageTab(
                    "资产",
                    new AssetViewModel(assetSnapshots),
                    () => { }))),
    ];
    private static NavigationItem Page(string key, string title, string glyph, string description, IReadOnlyList<string> environmentLines)
        => new(key, title, glyph, description, new ShellPageViewModel(title, description, environmentLines));
}
