using CommunityToolkit.Mvvm.ComponentModel;

namespace Eve.Presentation.Shell;

/// <summary>主窗 ViewModel：导航状态、当前页标题与环境自检信息。</summary>
public sealed partial class MainWindowViewModel : ViewModelBase
{
    public MainWindowViewModel(IReadOnlyList<NavigationItem> navigationItems, IReadOnlyList<string> environmentLines)
    {
        ArgumentNullException.ThrowIfNull(navigationItems);
        ArgumentNullException.ThrowIfNull(environmentLines);

        NavigationItems = navigationItems;
        EnvironmentLines = environmentLines;
        SelectedNavigation = navigationItems.Count > 0 ? navigationItems[0] : null;
    }

    public string Title => "EVE 商人助手";

    public string Subtitle => "v2 骨架 · C# + Avalonia";

    public string Badge => "深色 · EVE 夜航";

    public IReadOnlyList<NavigationItem> NavigationItems { get; }

    public IReadOnlyList<string> EnvironmentLines { get; }

    [ObservableProperty]
    public partial NavigationItem? SelectedNavigation { get; set; }

    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪";

    public string CurrentPageTitle => SelectedNavigation?.Title ?? "未选择页面";

    public string CurrentPageHint => SelectedNavigation?.Description ?? string.Empty;

    public string FooterText => "字体：Segoe UI Variable / Microsoft YaHei UI · 主题 token：ThemeDictionaries";

    partial void OnSelectedNavigationChanged(NavigationItem? value)
    {
        OnPropertyChanged(nameof(CurrentPageTitle));
        OnPropertyChanged(nameof(CurrentPageHint));
        StatusText = value is null ? "就绪" : $"已切换到「{value.Title}」";
    }
}
