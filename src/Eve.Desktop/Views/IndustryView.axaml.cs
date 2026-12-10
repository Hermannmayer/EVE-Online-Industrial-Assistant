using Avalonia.Controls;
using Avalonia.Interactivity;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>The industry page: one page, three views.</summary>
/// <remarks>
/// The switcher is wired in code rather than bound because the shared filter has to survive
/// a switch: the view model owns it, and the radio buttons only tell it which view is wanted.
/// </remarks>
public partial class IndustryView : UserControl
{
    /// <summary>Create the view.</summary>
    public IndustryView()
    {
        InitializeComponent();

        this.FindControl<RadioButton>("ViewSwitch0")!.Click += (_, _) => Select(0);
        this.FindControl<RadioButton>("ViewSwitch1")!.Click += (_, _) => Select(1);
        this.FindControl<RadioButton>("ViewSwitch2")!.Click += (_, _) => Select(2);
        this.FindControl<RadioButton>("ViewSwitch3")!.Click += (_, _) => Select(3);

        AttachedToVisualTree += (_, _) => (DataContext as Eve.Presentation.Plans.IndustryViewModel)?.EnsureLoaded();
    }

    /// <summary>Open the hangar configuration dialog.</summary>
    /// <param name="sender">The button.</param>
    /// <param name="e">Event args.</param>
    private async void OnHangarSettingsClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not Eve.Presentation.Plans.IndustryViewModel viewModel
            || TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var dialog = new HangarSettingsWindow(viewModel.CreateHangarSettings());
        if (await dialog.ShowDialog<bool>(owner))
        {
            // 机库倍率变了，计划表的成本列必须跟着重算。
            viewModel.PlanTable.Reload();
        }
    }

    /// <summary>Open the line launcher.</summary>
    /// <param name="sender">The button.</param>
    /// <param name="e">Event args.</param>
    private async void OnLauncherClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not Eve.Presentation.Plans.IndustryViewModel viewModel
            || TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var dialog = new LauncherWindow(viewModel.CreateLauncher());
        await dialog.ShowDialog(owner);

        // 启动会改变计划状态与产线占用，回到页面必须重读，否则表里还是旧状态。
        viewModel.PlanTable.Reload();
    }

    private void Select(int index)
    {
        if (DataContext is Eve.Presentation.Plans.IndustryViewModel viewModel)
        {
            viewModel.SelectedView = index;
        }
    }
}
