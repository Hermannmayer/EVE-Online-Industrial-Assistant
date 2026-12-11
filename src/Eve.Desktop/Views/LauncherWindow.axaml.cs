using Avalonia.Controls;
using Avalonia.Input.Platform;
using Avalonia.Interactivity;
using Eve.Desktop.Platform;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Views;

/// <summary>The line launcher floating window.</summary>
public partial class LauncherWindow : Window
{
    public LauncherWindow()
    {
        InitializeComponent();
        WindowPinHelper.AttachPinReassertion(this, () => PinCheckBox.IsChecked == true);
        PinCheckBox.IsCheckedChanged += (_, _) => WindowPinHelper.ApplyPin(this, PinCheckBox.IsChecked == true);

        ReloadButton.Click += (_, _) =>
        {
            if (DataContext is LauncherViewModel vm)
            {
                vm.Reload();
            }
        };

        StartButton.Click += (_, _) =>
        {
            if (DataContext is LauncherViewModel vm)
            {
                vm.StartAll();
            }
        };

        CopySelectedNameButton.Click += async (_, _) =>
        {
            if (DataContext is LauncherViewModel vm && vm.SelectedCard is { } card)
            {
                await CopyTextAsync(card.Name, vm);
            }
        };

        CloseButton.Click += (_, _) => Close();
    }

    public LauncherWindow(LauncherViewModel viewModel)
        : this()
    {
        ArgumentNullException.ThrowIfNull(viewModel);
        DataContext = viewModel;
    }

    private void OnStartCardClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is LauncherViewModel vm && sender is Control { DataContext: LauncherCardViewModel card })
        {
            vm.StartCardCommand.Execute(card);
        }
    }

    private void OnCompleteCardClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is LauncherViewModel vm && sender is Control { DataContext: LauncherCardViewModel card })
        {
            vm.CompleteCardCommand.Execute(card);
        }
    }

    private async void OnCopyCardNameClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is LauncherViewModel vm && sender is Control { DataContext: LauncherCardViewModel card })
        {
            await CopyTextAsync(card.Name, vm);
        }
    }

    private async Task CopyTextAsync(string text, LauncherViewModel vm)
    {
        var cb = TopLevel.GetTopLevel(this)?.Clipboard;
        if (cb is not null)
        {
            await cb.SetTextAsync(text);
        }

        vm.StatusText = $"已复制：{text}";
    }
}
