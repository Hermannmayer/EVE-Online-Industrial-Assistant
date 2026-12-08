using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Startable;

namespace Eve.Desktop.Views;

/// <summary>可开工页。</summary>
public partial class StartableView : UserControl
{
    /// <summary>创建页面。</summary>
    public StartableView()
    {
        AvaloniaXamlLoader.Load(this);
        DataContextChanged += OnDataContextChanged;
    }

    /// <summary>首次拿到 ViewModel 时加载数据。</summary>
    /// <param name="sender">事件源。</param>
    /// <param name="e">事件参数。</param>
    /// <remarks>漏了这一步页面就是空白的 —— 构造期不查库。</remarks>
    private void OnDataContextChanged(object? sender, System.EventArgs e)
    {
        if (DataContext is StartableViewModel viewModel)
        {
            viewModel.EnsureLoaded();
        }
    }
}

