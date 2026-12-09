using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Cart;

namespace Eve.Desktop.Views;

/// <summary>Trade cart page.</summary>
public partial class CartView : UserControl
{
    /// <summary>Create the page.</summary>
    public CartView()
    {
        AvaloniaXamlLoader.Load(this);
        DataContextChanged += OnDataContextChanged;
    }

    /// <summary>Load data the first time a view model arrives.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>Without this the page stays blank.</remarks>
    private void OnDataContextChanged(object? sender, System.EventArgs e)
    {
        if (DataContext is CartViewModel viewModel)
        {
            viewModel.EnsureLoaded();
        }
    }
}