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
using Eve.Presentation.Pages;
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
        Eve.Application.Market.IContractItemsFiller? contractItemsFiller = null,
        Eve.Application.IChangeFeed? changeFeed = null,
        IScoringQuery? scoringQuery = null,
        Eve.Presentation.Services.IDialogService? dialogs = null,
        IMarketIndexService? indexService = null,
        IHangarConfigRepository? hangarRepo = null,
        IResearchCostQuery? researchCostQuery = null) =>
    [
        new NavigationItem(
            "query", "物品查询", "◇", "物品检索与型号树。",
            new QueryPageViewModel(
                new ItemBrowserViewModel(itemQuery, hubPriceQuery, recipeSource, marketPriceQuery, refineQuery, openOrderQuery, charCapacity),
                itemQuery,
                assetSnapshots: assetSnapshots,
                openOrders: openOrderQuery,
                priceHistory: priceHistory,
                watchlist: watchlistRepository,
                dialogs: dialogs,
                orderImport: orderImport,
                priceRefresh: prices,
                scoringQuery: scoringQuery,
                changeFeed: changeFeed),
            iconData: "M15.5 14h-.79l-.28-.27A6.47 6.47 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z",
            iconBrushKey: "EvePrimary"),
        new NavigationItem(
            "estimate", "估价", "≈", "复制物品列表后估价。",
            new EstimatePageViewModel(
                new PricingViewModel(nameAppraisal, refineYields),
                dialogs,
                prices,
                changeFeed),
            iconData: "M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-2 10h-4v4h-2v-4H7v-2h4V7h2v4h4v2z",
            iconBrushKey: "EveAccentYellow"),
        new NavigationItem(
            "industry", "工业制造", "▤", "生产计划与甘特图。",
            new IndustryViewModel(
                new PlanTableViewModel(planQuery, planRepository, layoutStore, planExecution, staleProfits, planEditCommand, decomposePreview, decompose, dialogs, blueprintLibraryQuery),
                new GanttViewModel(planQuery),
                new StartableViewModel(startableQuery, inventoryQuery),
                new ProcurementViewModel(procurementQuery, inventoryCommand, planExecution, planQuery, changeFeed),
                settingsStore,
                hangars,
                rigs,
                charCapacity,
                planQuery,
                planExecution,
                decomposePreview,
                dialogs,
                itemQuery,
                scoringQuery,
                changeFeed),
            iconData: "M19.14 12.94c.04-.31.06-.63.06-.94s-.02-.63-.06-.94l2.03-1.58a.49.49 0 0 0 .12-.61l-1.92-3.32a.49.49 0 0 0-.59-.22l-2.39.96c-.5-.38-1.03-.7-1.62-.94l-.36-2.54a.48.48 0 0 0-.48-.41h-3.84c-.24 0-.44.17-.47.41l-.36 2.54c-.59.24-1.13.57-1.62.94l-2.39-.96c-.22-.08-.47 0-.59.22L2.74 8.87a.49.49 0 0 0 .12.61l2.03 1.58c-.04.31-.06.63-.06.94s.02.63.06.94l-2.03 1.58a.49.49 0 0 0-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.03.7 1.62.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.47-.41l.36-2.54c.59-.24 1.13-.56 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32a.49.49 0 0 0-.12-.61l-2.03-1.58zM12 15.6A3.6 3.6 0 1 1 12 8.4a3.6 3.6 0 0 1 0 7.2z",
            iconBrushKey: "EveAccentOrange"),
        new NavigationItem(
            "trade", "市场贸易", "⇄", "跨星域套利扫描与购物车。",
            new TradePageViewModel(
                new MarketViewModel(arbitrage),
                new CartViewModel(tradeCart),
                dialogs),
            iconData: "M6.99 11L3 15l3.99 4v-3H14v-2H6.99v-3zM21 9l-3.99-4v3H10v2h7.01v3L21 9z",
            iconBrushKey: "EveAccentGreen"),
        new NavigationItem(
            "monitor", "市场监控", "◭", "关注列表与市场大盘。",
            new MarketMonitorPageViewModel(
                new PulseViewModel(priceHistory, itemQuery, moverQuery),
                new WatchlistViewModel(watchlistQuery, watchlistRepository),
                new ChainViewModel(chain),
                indexService,
                priceHistory,
                itemQuery,
                planRepository,
                changeFeed,
                recipeSource,
                dialogs),
            iconData: "M3 17l6-6 4 4 8-8v5h2V3h-9v2h5l-6 6-4-4-8 8z",
            iconBrushKey: "EveAccentRed"),
        new NavigationItem(
            "contract", "合同市场", "◫", "合同捡漏。",
            new ContractViewModel(contractQuery, contractItemsFiller, refreshService: contractRefresh),
            iconData: "M14 2H6c-1.1 0-2 .9-2 2v16c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V8l-6-6zm2 16H8v-2h8v2zm0-4H8v-2h8v2zm-3-5V3.5L18.5 9H13z",
            iconBrushKey: "EveAccentPurple"),
        new NavigationItem(
            "storage", "仓库管理", "▣", "机库库存 / 蓝图库 / 资产快照。",
            new StoragePageViewModel(
                new InventoryViewModel(inventoryQuery, plannedUsageQuery, marketValuationQuery, assetSync, inventoryCommand, inventoryImport),
                new BlueprintLibraryViewModel(blueprintLibraryQuery, blueprintEconomicsQuery, pasteQuery, blueprintSync, null, settingsStore),
                hangarRepo,
                dialogs,
                researchCostQuery,
                inventoryCommand: inventoryCommand,
                importService: inventoryImport,
                blueprintSync: blueprintSync,
                planRepo: planRepository,
                changeFeed: changeFeed),
            iconData: "M20 6h-8l-2-2H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2zm0 12H4V8h16v10z",
            iconBrushKey: "EveAccentCyan"),
    ];
}
