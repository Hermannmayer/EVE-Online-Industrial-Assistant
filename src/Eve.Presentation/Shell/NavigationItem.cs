using CommunityToolkit.Mvvm.ComponentModel;

namespace Eve.Presentation.Shell;

/// <summary>导航项：标题、图标与页面 VM 都由 VM 提供，视图只渲染（架构文档 §4.4）。</summary>
public sealed partial class NavigationItem : ObservableObject
{
    public NavigationItem(string key, string title, string glyph, string description, ViewModelBase page)
    {
        Key = key;
        Title = title;
        Glyph = glyph;
        Description = description;
        Page = page;
    }

    public string Key { get; }

    public string Title { get; }

    public string Glyph { get; }

    public string Description { get; }

    public ViewModelBase Page { get; }

    [ObservableProperty]
    public partial bool IsActive { get; set; }
}
