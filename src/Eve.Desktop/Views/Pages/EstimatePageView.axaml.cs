using Avalonia.Controls;
using Avalonia.Input.Platform;
using Eve.Presentation.Pages;

namespace Eve.Desktop.Views.Pages;

/// <summary>页面 2：估价视图（2 行 3 组工具栏 + 精确 8 列 + 内联编辑器）。</summary>
public partial class EstimatePageView : UserControl
{
    /// <summary>创建估价视图。</summary>
    public EstimatePageView()
    {
        InitializeComponent();

        PasteButton.Click += async (_, _) =>
        {
            if (DataContext is not EstimatePageViewModel vm)
            {
                return;
            }

            var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
            var text = clipboard is not null ? await clipboard.TryGetTextAsync().ConfigureAwait(true) : null;
            vm.PasteFromClipboardText(text);
        };

        EstimateGrid.DoubleTapped += (_, _) =>
        {
            if (DataContext is EstimatePageViewModel vm)
            {
                vm.BeginEditQuantityCommand.Execute(null);
            }
        };
    }
}
