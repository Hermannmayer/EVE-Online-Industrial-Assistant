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
        IPlanEditCommand? planEditCommand = null) =>
    [
        new NavigationItem(
            "items",
            "物品查询",
            "◇",
            "物品检索：按中英文名模糊搜索，展示分组与体积。",
            new ItemBrowserViewModel(itemQuery, hubPriceQuery, recipeSource, marketPriceQuery, refineQuery, openOrderQuery)),
        new NavigationItem(
            "pricing",
            "估价",
            "≈",
            "复制物品列表后估价，价格可信度三态在此展示。",
            new PricingViewModel(nameAppraisal)),
        new NavigationItem(
            "watchlist",
            "市场监控",
            "◭",
            "关注列表：涨跌追踪与买卖价预警。",
            new WatchlistViewModel(watchlistQuery, watchlistRepository)),
        new NavigationItem(
            "contracts",
            "合同市场",
            "◫",
            "合同捡漏：内容物市价 vs 标价，含可信度三态。",
            new ContractViewModel(contractQuery)),
        new NavigationItem(
            "market",
            "市场贸易",
            "⇄",
            "跨星域套利扫描：从便宜的地方买，到贵的地方卖。",
            new MarketViewModel(arbitrage)),
        new NavigationItem(
            "pulse",
            "市场大盘",
            "📈",
            "价格走势与趋势/波动/流动性判定。",
            new PulseViewModel(priceHistory, itemQuery, moverQuery)),
        new NavigationItem(
            "plans",
            "工业计划",
            "▤",
            "制造计划表：20 列（与 v1 plan_table_constants.py 一致），备注/人物/设施/轮数可行内编辑。",
            new PlanTableViewModel(
                planQuery, planRepository, layoutStore, planExecution, staleProfits, planEditCommand)),
        new NavigationItem(
            "startable",
            "可开工",
            "▶",
            "按现有库存反查能开工哪些蓝图（v1 工业页的「可开工」视图）。",
            new StartableViewModel(startableQuery, inventoryQuery)),
        new NavigationItem(
            "gantt",
            "生产甘特图",
            "▦",
            "按 BOM 依赖排期：母项接在子项之后，在产只画剩余时长。",
            new GanttViewModel(planQuery)),
        new NavigationItem(
            "procurement",
            "采购助手",
            "◱",
            "按在产计划汇总待采料，扣除库存后给出采购清单与总成本。",
            new ProcurementViewModel(procurementQuery)),
        new NavigationItem(
            "cart",
            "购物车",
            "🛒",
            "贸易购物车：按方向分组的待采购清单，边扫市场边加。",
            new CartViewModel(tradeCart)),
        new NavigationItem(
            "blueprints",
            "蓝图库",
            "◫",
            "蓝图库：v1 的 14 列 + 机库来源列。",
            new BlueprintLibraryViewModel(
                blueprintLibraryQuery, blueprintEconomicsQuery, pasteQuery, blueprintSync)),
        new NavigationItem(
            "inventory",
            "库存",
            "▣",
            "机库与仓库库存：v1 的 10 列 + 机库来源列。",
            new InventoryViewModel(
                inventoryQuery,
                plannedUsageQuery,
                marketValuationQuery,
                assetSync,
                inventoryCommand,
                inventoryImport)
            {
                AuthorizedCharacters = authorizedCharacters,
            }),
        new NavigationItem(
            "assets",
            "资产",
            "◈",
            "资产快照与「钱在哪」的四项拆分。",
            new AssetViewModel(assetSnapshots)),
        new NavigationItem(
            "chain",
            "传导链",
            "⌁",
            "从产物逐级下钻材料：用量、成本占比、涨跌与「未跟涨度」。",
            new ChainViewModel(chain)),
        new NavigationItem(
            "chat",
            "AI 助手",
            "◆",
            "用自然语言问库存、行情、蓝图与计划；数字全部来自本地数据。",
            new ChatViewModel(aiChat, settingsStore)),
        new NavigationItem(
            "settings",
            "设置",
            "⚙",
            "ESI 应用配置与角色授权。",
            new SettingsViewModel(
                appSettings, esiLogin, esiTokens, esiOptionsFactory, sdeImport, prices,
                priceHistoryRefresh, contractRefresh, orderImport)),
    ];

    private static NavigationItem Page(string key, string title, string glyph, string description, IReadOnlyList<string> environmentLines)
        => new(key, title, glyph, description, new ShellPageViewModel(title, description, environmentLines));
}
