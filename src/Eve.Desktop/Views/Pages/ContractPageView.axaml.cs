using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Input.Platform;
using Eve.Presentation.Contracts;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 6：合同市场视图（3 Tab 10/12/10 列 + 4 态跳数 + 13 列明细）。</summary>
public partial class ContractPageView : UserControl
{
    /// <summary>创建合同市场视图。</summary>
    public ContractPageView()
    {
        InitializeComponent();

        IssuerSearchBox.KeyDown += (_, e) =>
        {
            if (e.Key == Key.Enter && DataContext is ContractViewModel vm)
            {
                vm.ReloadCommand.Execute(null);
            }
        };

        ContractsGrid.DoubleTapped += async (_, _) =>
        {
            if (DataContext is not ContractViewModel vm || vm.SelectedRow is null)
            {
                return;
            }

            await CopyToClipboardAsync(vm.SelectedRow.IssuerText);
            vm.StatusText = $"已复制发布者：{vm.SelectedRow.IssuerText}";
        };

        CopyIssuerButton.Click += async (_, _) =>
        {
            if (DataContext is not ContractViewModel vm || vm.SelectedRow is null)
            {
                return;
            }

            await CopyToClipboardAsync(vm.SelectedRow.IssuerText);
            vm.StatusText = $"已复制发布者：{vm.SelectedRow.IssuerText}";
        };

        CopyAllItemsButton.Click += async (_, _) =>
        {
            if (DataContext is not ContractViewModel vm)
            {
                return;
            }

            var text = vm.FormatAllDetailItemsText();
            if (string.IsNullOrEmpty(text))
            {
                vm.StatusText = "当前合同没有可复制的物品明细。";
                return;
            }

            await CopyToClipboardAsync(text);
            vm.StatusText = $"已复制 {vm.DetailItems.Count} 行合同物品明细。";
        };

        AttachedToVisualTree += (_, _) =>
        {
            if (DataContext is ContractViewModel vm)
            {
                vm.EnsureLoaded();
            }
        };
    }

    private void OnRegionSuggestionSelected(object? sender, SelectionChangedEventArgs e)
    {
        if (DataContext is ContractViewModel vm
            && sender is ListBox { SelectedItem: ContractRegionOption option })
        {
            vm.SelectRegionCommand.Execute(option);
        }
    }

    private async Task CopyToClipboardAsync(string text)
    {
        var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
        if (clipboard is not null)
        {
            await clipboard.SetTextAsync(text).ConfigureAwait(true);
        }
    }
}
