using Avalonia.Controls;
using Avalonia.Input.Platform;
using Eve.Desktop.Views;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Pages;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 7：仓库管理视图（共享机库选择 + 库存 10 列 + 蓝图 14 列 + 多选）。</summary>
public partial class StoragePageView : UserControl
{
    private StoragePageViewModel? _vm;

    /// <summary>创建仓库管理视图。</summary>
    public StoragePageView()
    {
        InitializeComponent();

        IncrementalPasteButton.Click += async (_, _) =>
        {
            if (DataContext is not StoragePageViewModel vm)
            {
                return;
            }

            var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
            var text = clipboard is not null ? await clipboard.TryGetTextAsync().ConfigureAwait(true) : null;
            await vm.ImportIncrementalTextAsync(text).ConfigureAwait(true);
        };

        WalletPasteButton.Click += async (_, _) =>
        {
            if (DataContext is not StoragePageViewModel vm)
            {
                return;
            }

            var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
            var text = clipboard is not null ? await clipboard.TryGetTextAsync().ConfigureAwait(true) : null;
            vm.ImportWalletTransactions(text);
        };

        PasteBlueprintButton.Click += async (_, _) =>
        {
            if (DataContext is not StoragePageViewModel vm)
            {
                return;
            }

            var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
            var text = clipboard is not null ? await clipboard.TryGetTextAsync().ConfigureAwait(true) : null;
            await vm.ImportBlueprintsTextAsync(text).ConfigureAwait(true);
        };

        AttachedToVisualTree += async (_, _) =>
        {
            if (DataContext is StoragePageViewModel vm)
            {
                await vm.EnsureLoadedAsync().ConfigureAwait(true);
            }
        };
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (_vm is not null)
        {
            _vm.SummaryGridRequested -= OnSummaryGridRequested;
        }

        _vm = DataContext as StoragePageViewModel;
        if (_vm is not null)
        {
            _vm.SummaryGridRequested += OnSummaryGridRequested;
        }
    }

    private void OnSummaryGridRequested(SummaryGridViewModel summary)
    {
        var dialog = new SummaryGridWindow(summary);
        if (TopLevel.GetTopLevel(this) is Window owner)
        {
            dialog.Topmost = Eve.Desktop.Platform.WindowPinHelper.IsWindowTopmost(owner);
            _ = dialog.ShowDialog(owner);
        }
        else
        {
            dialog.Show();
        }
    }
}
