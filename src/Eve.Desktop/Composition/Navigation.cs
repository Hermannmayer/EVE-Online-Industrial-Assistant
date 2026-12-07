using Eve.Presentation.Shell;

namespace Eve.Desktop.Composition;

/// <summary>
/// 七个导航页的壳（架构文档 §5.1）。P4 起逐页替换成真实 PageViewModel。
/// </summary>
internal static class Navigation
{
    public static IReadOnlyList<NavigationItem> Build() =>
    [
        new NavigationItem("items", "物品查询", "◇", "物品检索与全物品浏览的入口页面，P4 落地。"),
        new NavigationItem("pricing", "估价", "≈", "复制物品列表后估价，价格可信度三态在此展示。"),
        new NavigationItem("market", "市场贸易", "⇄", "市场订单、贸易购物车与利润核算。"),
        new NavigationItem("plans", "工业计划", "▤", "制造计划表与甘特图，20 列编辑型表格的主战场。"),
        new NavigationItem("inventory", "库存", "▣", "机库与仓库库存，人工录入与对账。"),
        new NavigationItem("assets", "资产", "◈", "资产快照与历史曲线。"),
        new NavigationItem("settings", "设置", "⚙", "主题、密度、数据目录与 AI 配置。"),
    ];
}
