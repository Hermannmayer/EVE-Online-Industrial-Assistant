using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Contracts;

namespace Eve.Desktop.Views;

/// <summary>合同市场页。</summary>
public partial class ContractView : UserControl
{
    /// <summary>创建页面。</summary>
    public ContractView()
    {
        AvaloniaXamlLoader.Load(this);
        DataContextChanged += OnDataContextChanged;
    }

    /// <summary>首次拿到 ViewModel 时加载数据。</summary>
    /// <param name="sender">事件源。</param>
    /// <param name="e">事件参数。</param>
    /// <remarks>
    /// **漏了这一步页面就是空白的** —— 构造期不查库，加载时机必须放在这里。
    /// 这个坑在另外四个页面上都踩过。
    /// </remarks>
    private void OnDataContextChanged(object? sender, System.EventArgs e)
    {
        if (DataContext is ContractViewModel viewModel)
        {
            viewModel.EnsureLoaded();
        }
    }
}

