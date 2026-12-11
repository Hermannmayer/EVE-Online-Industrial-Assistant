using Avalonia.Controls;
using Eve.Presentation.Assets;

namespace Eve.Desktop.Dialogs;

/// <summary>Modal window for <see cref="AssetViewModel"/>.</summary>
public partial class AssetSnapshotWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="AssetSnapshotWindow"/>.</summary>
    public AssetSnapshotWindow()
    {
        InitializeComponent();
        CloseButton.Click += (_, _) => Close(true);
        Opened += (_, _) =>
        {
            if (DataContext is AssetViewModel vm)
            {
                vm.EnsureLoaded();
            }
        };
    }
}
