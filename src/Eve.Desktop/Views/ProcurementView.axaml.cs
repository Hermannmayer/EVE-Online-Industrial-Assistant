using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Procurement;

namespace Eve.Desktop.Views;

/// <summary>Procurement helper page.</summary>
public partial class ProcurementView : UserControl
{
    /// <summary>Create the page.</summary>
    public ProcurementView()
    {
        AvaloniaXamlLoader.Load(this);
        DataContextChanged += OnDataContextChanged;
    }

    /// <summary>Load data the first time a view model arrives.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// Without this the page stays blank: the view model deliberately does not query
    /// in its constructor, so startup does not block on every page at once.
    /// </remarks>
    private void OnDataContextChanged(object? sender, System.EventArgs e)
    {
        if (DataContext is ProcurementViewModel viewModel)
        {
            viewModel.EnsureLoaded();
        }
    }
}