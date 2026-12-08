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
using Eve.Presentation.Assets;
using Eve.Presentation.Chain;
using Eve.Presentation.Chat;
using Eve.Presentation.Market;
using Eve.Presentation.Plans;
using Eve.Presentation.Pricing;
using Eve.Presentation.Settings;
using Eve.Presentation.Shell;
using Eve.Presentation.Spike;

namespace Eve.Desktop.Composition;

/// <summary>七个导航页 + 表格 spike 页（架构文档 §5.1；P4 起逐页替换成真实页面）。</summary>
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
        IInventoryCommand? inventoryCommand) =>
    [
        new NavigationItem(
            "items",
            "物品查询",
            "◇",
            "物品检索：按中英文名模糊搜索，展示分组与体积。",
            new ItemBrowserViewModel(itemQuery)),
        new NavigationItem(
            "pricing",
            "估价",
            "≈",
            "复制物品列表后估价，价格可信度三态在此展示。",
            new PricingViewModel(nameAppraisal)),
        new NavigationItem(
            "market",
            "市场贸易",
            "⇄",
            "跨星域套利扫描：从便宜的地方买，到贵的地方卖。",
            new MarketViewModel(arbitrage)),
        new NavigationItem(
            "plans",
            "工业计划",
            "▤",
            "制造计划表：20 列（与 v1 plan_table_constants.py 一致），备注/人物/设施/轮数可行内编辑。",
            new PlanTableViewModel(planQuery, planRepository, layoutStore)),
        new NavigationItem(
            "blueprints",
            "蓝图库",
            "◫",
            "蓝图库：14 列（与 v1 BlueprintTableModel._HEADERS 一致）。",
            new BlueprintLibraryViewModel(blueprintLibraryQuery, blueprintEconomicsQuery)),
        new NavigationItem(
            "inventory",
            "库存",
            "▣",
            "机库与仓库库存：10 列（与 v1 InvTableModel._HEADERS 一致）。",
            new InventoryViewModel(
                inventoryQuery,
                plannedUsageQuery,
                marketValuationQuery,
                assetSync,
                inventoryCommand)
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
            "spike",
            "表格 spike",
            "▦",
            "P0 验收：20 列 × 5000 行、三列行内编辑、表头右键切列、键控刷新保滚动。",
            new SpikeTableViewModel()),
        new NavigationItem(
            "settings",
            "设置",
            "⚙",
            "ESI 应用配置与角色授权。",
            new SettingsViewModel(appSettings, esiLogin, esiTokens, esiOptionsFactory, sdeImport, prices)),
    ];

    private static NavigationItem Page(string key, string title, string glyph, string description, IReadOnlyList<string> environmentLines)
        => new(key, title, glyph, description, new ShellPageViewModel(title, description, environmentLines));
}
