using Eve.Application.Queries;
using Eve.Presentation.Items;
using Eve.Presentation.Shell;
using Eve.Presentation.Spike;

namespace Eve.Desktop.Composition;

/// <summary>七个导航页 + 表格 spike 页（架构文档 §5.1；P4 起逐页替换成真实页面）。</summary>
internal static class Navigation
{
    public static IReadOnlyList<NavigationItem> Build(IReadOnlyList<string> environmentLines, IItemQuery? itemQuery) =>
    [
        new NavigationItem(
            "items",
            "物品查询",
            "◇",
            "物品检索：按中英文名模糊搜索，展示分组与体积。",
            new ItemBrowserViewModel(itemQuery)),
        Page("pricing", "估价", "≈", "复制物品列表后估价，价格可信度三态在此展示。", environmentLines),
        Page("market", "市场贸易", "⇄", "市场订单、贸易购物车与利润核算。", environmentLines),
        Page("plans", "工业计划", "▤", "制造计划表与甘特图，20 列编辑型表格的主战场。", environmentLines),
        Page("inventory", "库存", "▣", "机库与仓库库存，人工录入与对账。", environmentLines),
        Page("assets", "资产", "◈", "资产快照与历史曲线。", environmentLines),
        new NavigationItem(
            "spike",
            "表格 spike",
            "▦",
            "P0 验收：20 列 × 5000 行、三列行内编辑、表头右键切列、键控刷新保滚动。",
            new SpikeTableViewModel()),
        Page("settings", "设置", "⚙", "主题、密度、数据目录与 AI 配置。", environmentLines),
    ];

    private static NavigationItem Page(string key, string title, string glyph, string description, IReadOnlyList<string> environmentLines)
        => new(key, title, glyph, description, new ShellPageViewModel(title, description, environmentLines));
}
