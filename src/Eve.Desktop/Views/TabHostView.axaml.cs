using Avalonia.Controls;

namespace Eve.Desktop.Views;

/// <summary>Hosts a merged page's tabs.</summary>
/// <remarks>
/// The child pages keep their own views and load themselves; this only supplies the tab shell
/// and asks the page to load the visible tab the first time it appears.
/// </remarks>
public partial class TabHostView : UserControl
{
    /// <summary>Create the view.</summary>
    public TabHostView()
    {
        InitializeComponent();

        AttachedToVisualTree += (_, _) =>
            (DataContext as Eve.Presentation.Shell.TabHostViewModel)?.EnsureLoaded();
    }
}
