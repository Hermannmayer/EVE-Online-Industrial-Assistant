using Avalonia.Controls;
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

        ContractsGrid.DoubleTapped += async (_, _) =>
        {
            if (DataContext is not ContractViewModel vm || vm.SelectedRow is null)
            {
                return;
            }

            var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
            if (clipboard is not null)
            {
                await clipboard.SetTextAsync(vm.SelectedRow.IssuerText).ConfigureAwait(true);
            }

            vm.StatusText = $"已复制发布者：{vm.SelectedRow.IssuerText}";
        };

        AttachedToVisualTree += (_, _) =>
        {
            if (DataContext is ContractViewModel vm)
            {
                vm.EnsureLoaded();
            }
        };
    }
}
