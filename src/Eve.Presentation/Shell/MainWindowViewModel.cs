using CommunityToolkit.Mvvm.ComponentModel;

namespace Eve.Presentation.Shell;

/// <summary>主窗 ViewModel：导航状态与状态栏；页面内容由 SelectedNavigation.Page 提供。</summary>
public sealed partial class MainWindowViewModel : ViewModelBase
{
    public MainWindowViewModel(IReadOnlyList<NavigationItem> navigationItems, string? initialKey = null)
    {
        ArgumentNullException.ThrowIfNull(navigationItems);

        NavigationItems = navigationItems;
        SelectedNavigation = navigationItems.FirstOrDefault(item => item.Key == initialKey) ?? navigationItems.FirstOrDefault();
    }

    public string Title => "EVE 商人助手";

    public string Subtitle => "v2 骨架 · C# + Avalonia";

    public string Badge => "深色 · EVE 夜航";

    public IReadOnlyList<NavigationItem> NavigationItems { get; }

    [ObservableProperty]
    public partial NavigationItem? SelectedNavigation { get; set; }

    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪";

    public string FooterText => "字体：Segoe UI Variable / Microsoft YaHei UI · 主题 token：ThemeDictionaries";

    partial void OnSelectedNavigationChanged(NavigationItem? value)
    {
        StatusText = value is null ? "就绪" : $"已切换到「{value.Title}」";
    }
}
