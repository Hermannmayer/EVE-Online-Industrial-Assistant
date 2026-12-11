using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Threading;
using Eve.Presentation.Pages;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 1：物品查询视图（3 态工作区 + suggestPopup + 60s 轮询）。</summary>
public partial class QueryPageView : UserControl
{
    private DispatcherTimer? _pollTimer;

    /// <summary>创建物品查询视图。</summary>
    public QueryPageView()
    {
        InitializeComponent();

        SearchBox.GotFocus += (_, _) =>
        {
            if (DataContext is QueryPageViewModel vm)
            {
                vm.OpenSuggestionsOnFocus();
            }
        };

        SearchBox.KeyDown += (_, e) =>
        {
            if (DataContext is not QueryPageViewModel vm)
            {
                return;
            }

            if (e.Key == Key.Enter)
            {
                vm.SelectFirstSuggestion();
                e.Handled = true;
            }
            else if (e.Key == Key.Escape)
            {
                vm.IsSuggestOpen = false;
                e.Handled = true;
            }
        };

        SuggestList.SelectionChanged += (_, _) =>
        {
            if (DataContext is QueryPageViewModel vm && SuggestList.SelectedItem is QuerySuggestItem item)
            {
                vm.SelectSuggestCommand.Execute(item);
                SuggestList.SelectedItem = null;
            }
        };

        AttachedToVisualTree += async (_, _) =>
        {
            if (DataContext is QueryPageViewModel vm)
            {
                await vm.RefreshDashboardAsync().ConfigureAwait(true);
            }

            _pollTimer ??= new DispatcherTimer { Interval = TimeSpan.FromSeconds(60) };
            _pollTimer.Tick += OnPollTick;
            _pollTimer.Start();
        };

        DetachedFromVisualTree += (_, _) =>
        {
            if (_pollTimer is not null)
            {
                _pollTimer.Stop();
                _pollTimer.Tick -= OnPollTick;
            }

            if (DataContext is QueryPageViewModel vm)
            {
                vm.Shutdown();
            }
        };
    }

    private async void OnPollTick(object? sender, EventArgs e)
    {
        if (DataContext is QueryPageViewModel vm && vm.IsDashboard)
        {
            await vm.RefreshDashboardAsync().ConfigureAwait(true);
        }
    }
}
