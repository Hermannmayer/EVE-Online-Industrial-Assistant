using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using Eve.Desktop.Dialogs;
using Eve.Desktop.Platform;
using Eve.Desktop.Views;
using Eve.Presentation;
using Eve.Presentation.Assets;
using Eve.Presentation.Blueprints;
using Eve.Presentation.Cart;
using Eve.Presentation.Chat;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Procurement;
using Eve.Presentation.Services;
using Eve.Presentation.Settings;
using Eve.Presentation.Startable;

namespace Eve.Desktop.Services;

/// <summary>Avalonia implementation of <see cref="IDialogService"/>.</summary>
public sealed class AvaloniaDialogService : IDialogService
{
    private readonly Dictionary<Type, Func<Window>> _viewFactories = [];
    private readonly Dictionary<string, Window> _toolWindows = new(StringComparer.Ordinal);

    /// <summary>Initializes the dialog service and registers built-in custom dialog views.</summary>
    public AvaloniaDialogService()
    {
        RegisterView<HangarManagerViewModel>(static () => new HangarManagerWindow());
        RegisterView<CharacterManagerViewModel>(static () => new CharacterManagerWindow());
        RegisterView<SettingsViewModel>(static () => new SystemSettingsWindow());
        RegisterView<InitWizardViewModel>(static () => new InitWizardWindow());
        RegisterView<ProcurementViewModel>(static () => new ProcurementWindow());
        RegisterView<LauncherViewModel>(static () => new LauncherWindow());
        RegisterView<CartViewModel>(static () => new TradeCartWindow());
        RegisterView<StartableViewModel>(static () => new StartableWindow());
        RegisterView<BomBreakdownViewModel>(static () => new BomBreakdownWindow());
        RegisterView<ResearchCostViewModel>(static () => new ResearchCostWindow());
        RegisterView<AssetViewModel>(static () => new AssetSnapshotWindow());
        RegisterView<BlueprintReviewViewModel>(static () => new BlueprintReviewWindow());
        RegisterView<PriceHistoryChartViewModel>(static () => new PriceHistoryChartWindow());
        RegisterView<ChatViewModel>(static () => new AiAssistantWindow());
        RegisterView<OrderChangeViewModel>(static () => new OrderChangeDialog());
        RegisterView<ScoreParamsViewModel>(static () => new ScoreParamsWindow());
        RegisterView<CompareViewModel>(static () => new CompareWindow());
        RegisterView<BlueprintPickerViewModel>(static () => new BlueprintPickerWindow());
        RegisterView<ChildParallelViewModel>(static () => new ChildParallelWindow());
        RegisterView<MassParallelViewModel>(static () => new MassParallelWindow());
        RegisterView<PartialStartViewModel>(static () => new PartialStartWindow());
        RegisterView<CompletePlansViewModel>(static () => new CompletePlansWindow());
        RegisterView<InventionOutcomeListViewModel>(static () => new InventionOutcomeListWindow());
        RegisterView<ManufacturableItemsViewModel>(static () => new ManufacturableItemsWindow());
        RegisterView<BatchCostPriceViewModel>(static () => new BatchCostPriceDialog());
        RegisterView<AllItemsViewModel>(static () => new Window
        {
            Title = "全物品浏览器",
            Width = 860,
            Height = 580,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            ShowInTaskbar = false,
            Content = new Views.Pages.Query.AllItemsPane(),
        });
    }

    /// <summary>Register the window used for a view model type (called by T20–T25).</summary>
    /// <typeparam name="TViewModel">View model type.</typeparam>
    /// <param name="factory">Window factory.</param>
    public void RegisterView<TViewModel>(Func<Window> factory)
        where TViewModel : ViewModelBase
        => _viewFactories[typeof(TViewModel)] = factory;

    /// <inheritdoc />
    public async Task<bool> ConfirmAsync(string title, string message, string confirmText = "确定", string cancelText = "取消", bool isDestructive = false)
    {
        var window = new ConfirmWindow(title, message);
        window.FindControl<Button>("OkButton")!.Content = confirmText;
        window.FindControl<Button>("CancelButton")!.Content = cancelText;
        if (isDestructive)
        {
            var ok = window.FindControl<Button>("OkButton")!;
            ok.Bind(Avalonia.Controls.Primitives.TemplatedControl.BackgroundProperty, ok.GetResourceObservable("EveAccentRed"));
        }

        return await ShowModalAsync<bool>(window);
    }

    /// <inheritdoc />
    public async Task AlertAsync(string title, string message)
    {
        var window = new ConfirmWindow(title, message);
        window.FindControl<Button>("CancelButton")!.IsVisible = false;
        await ShowModalAsync<bool>(window);
    }

    /// <inheritdoc />
    public Task<string?> PromptTextAsync(string title, string label, string? initialValue = null, string? placeholder = null, bool multiline = false)
        => ShowModalAsync<string?>(new GenericTextInputWindow(title, label, initialValue, placeholder, multiline));

    /// <inheritdoc />
    public Task<IReadOnlyDictionary<string, string>?> ShowFormAsync(string title, IReadOnlyList<FormFieldSpec> fields, string confirmText = "保存")
        => ShowModalAsync<IReadOnlyDictionary<string, string>?>(new GenericFormWindow(title, fields, confirmText));

    /// <inheritdoc />
    public Task<PickerOption?> PickFromListAsync(string title, IReadOnlyList<PickerOption> options, string? searchPlaceholder = null)
        => ShowModalAsync<PickerOption?>(new GenericListPickerWindow(title, options, searchPlaceholder));

    /// <inheritdoc />
    public Task<TResult?> ShowCustomAsync<TViewModel, TResult>(TViewModel viewModel)
        where TViewModel : ViewModelBase
    {
        var window = CreateWindow(viewModel);
        return ShowModalAsync<TResult?>(window);
    }

    /// <inheritdoc />
    public void ShowToolWindow<TViewModel>(string windowKey, TViewModel viewModel, bool topmost = false)
        where TViewModel : ViewModelBase
    {
        if (_toolWindows.TryGetValue(windowKey, out var existing))
        {
            if (!existing.IsVisible)
            {
                existing.Show();
            }

            existing.Activate();
            WindowPinHelper.ApplyPin(existing, existing.Topmost);
            return;
        }

        var window = CreateWindow(viewModel);
        window.Closed += (_, _) => _toolWindows.Remove(windowKey);
        _toolWindows[windowKey] = window;
        WindowPinHelper.AttachPinReassertion(window, () => window.Topmost);
        window.Show();
        WindowPinHelper.ApplyPin(window, topmost);
    }

    /// <inheritdoc />
    public void CloseAllToolWindows()
    {
        foreach (var window in _toolWindows.Values.ToArray())
        {
            try
            {
                window.Close();
            }
            catch (InvalidOperationException)
            {
            }
        }

        _toolWindows.Clear();
    }

    private static Window? Owner =>
        (Avalonia.Application.Current?.ApplicationLifetime as IClassicDesktopStyleApplicationLifetime)?.MainWindow;

    private static Task<T> ShowModalAsync<T>(Window window)
    {
        var owner = Owner ?? throw new InvalidOperationException("没有可用的主窗口作为弹窗所有者。");
        if (WindowPinHelper.IsWindowTopmost(owner))
        {
            window.Topmost = true;
        }

        return window.ShowDialog<T>(owner);
    }

    private Window CreateWindow<TViewModel>(TViewModel viewModel)
        where TViewModel : ViewModelBase
    {
        if (!_viewFactories.TryGetValue(typeof(TViewModel), out var factory))
        {
            throw new InvalidOperationException($"没有为 {typeof(TViewModel).Name} 注册弹窗视图。");
        }

        var window = factory();
        window.DataContext = viewModel;
        return window;
    }
}
