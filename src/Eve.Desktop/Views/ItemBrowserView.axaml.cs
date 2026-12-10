using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Interactivity;
using Avalonia.Threading;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Items;

namespace Eve.Desktop.Views;

/// <summary>物品查询页视图。</summary>
public partial class ItemBrowserView : UserControl
{
    /// <summary>创建视图。</summary>
    public ItemBrowserView()
    {
        AvaloniaXamlLoader.Load(this);

        // 首次显示时才查库：构造期查库会让启动串行跑完所有页面。
        AttachedToVisualTree += (_, _) =>
        {
            var viewModel = DataContext as Eve.Presentation.Items.ItemBrowserViewModel;
            viewModel?.EnsureLoaded();
            viewModel?.ReloadCapacities();
        };

        // 双击复制单元格 / Ctrl+C 复制选中行（多选时按行拼成列）。
        // 放在 Load 之后，此时 Grid 已由 XAML 解析出来。
        Interaction.GridClipboard.Attach(this.FindControl<Avalonia.Controls.DataGrid>("Grid")!);

        _suggestionTimer.Tick += OnSuggestionTick;

        // 订阅视图模型的关键字变更：无论文本是用户敲的还是程序设的，都会重启防抖。
        DataContextChanged += (_, _) =>
        {
            if (DataContext is Eve.Presentation.Items.ItemBrowserViewModel viewModel)
            {
                viewModel.KeywordChanged -= OnViewModelKeywordChanged;
                viewModel.KeywordChanged += OnViewModelKeywordChanged;
            }
        };
    }

    /// <summary>搜索框回车即搜索。</summary>
    /// <param name="sender">事件源。</param>
    /// <param name="e">按键参数。</param>
    /// <remarks>副作用：触发一次查询。</remarks>
    private void OnSearchKeyDown(object? sender, KeyEventArgs e)
    {
        if (e.Key != Key.Enter || DataContext is not ItemBrowserViewModel viewModel)
        {
            return;
        }

        viewModel.Reload();
        e.Handled = true;
    }

    /// <summary>Debounce timer for the suggestion drop-down (spec 07 asks for 200 ms).</summary>
    /// <remarks>
    /// The timer lives in the view because the presentation project must not reference
    /// Avalonia. Restarting it on every keystroke is what makes it a debounce: only the
    /// pause at the end of typing triggers a query.
    /// </remarks>
    private readonly DispatcherTimer _suggestionTimer = new() { Interval = TimeSpan.FromMilliseconds(200) };

    /// <summary>Restart the debounce whenever the search text changes.</summary>
    /// <remarks>Kept for typing: the control event arrives before the binding updates.</remarks>
    private void OnKeywordTextChanged(object? sender, TextChangedEventArgs e) => RestartSuggestions();

    /// <summary>Restart the debounce when the view model's keyword changes.</summary>
    private void OnViewModelKeywordChanged(object? sender, EventArgs e) => RestartSuggestions();

    private void RestartSuggestions()
    {
        _suggestionTimer.Stop();
        _suggestionTimer.Start();
    }

    /// <summary>Fill the drop-down once typing pauses.</summary>
    private void OnSuggestionTick(object? sender, EventArgs e)
    {
        _suggestionTimer.Stop();
        (DataContext as Eve.Presentation.Items.ItemBrowserViewModel)?.UpdateSuggestions();
    }

    /// <summary>Clicking a suggestion puts its text in the box and searches.</summary>
    private void OnSuggestionPressed(object? sender, PointerPressedEventArgs e)
    {
        if (sender is not Avalonia.Controls.Control { DataContext: string name })
        {
            return;
        }

        if (DataContext is not Eve.Presentation.Items.ItemBrowserViewModel viewModel)
        {
            return;
        }

        viewModel.Keyword = name;
        viewModel.Suggestions.Clear();
        viewModel.Reload();
    }
}
