namespace Eve.Presentation.Shell;

/// <summary>导航项。标题与图标由 VM 提供，视图只渲染（架构文档 §4.4）。</summary>
public sealed record NavigationItem(string Key, string Title, string Glyph, string Description);
