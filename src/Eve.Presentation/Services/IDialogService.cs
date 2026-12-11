namespace Eve.Presentation.Services;

/// <summary>Dialog abstraction so view models never touch Avalonia directly.</summary>
public interface IDialogService
{
    /// <summary>Ask a yes/no question.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="message">Body text.</param>
    /// <param name="confirmText">Confirm button text.</param>
    /// <param name="cancelText">Cancel button text.</param>
    /// <param name="isDestructive">Whether the action is destructive.</param>
    /// <returns>True when confirmed.</returns>
    Task<bool> ConfirmAsync(string title, string message, string confirmText = "确定", string cancelText = "取消", bool isDestructive = false);

    /// <summary>Show an informational message.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="message">Body text.</param>
    /// <returns>A task that completes when the dialog closes.</returns>
    Task AlertAsync(string title, string message);

    /// <summary>Ask for a single text value.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="label">Prompt label.</param>
    /// <param name="initialValue">Initial text.</param>
    /// <param name="placeholder">Watermark text.</param>
    /// <param name="multiline">Whether to allow several lines.</param>
    /// <returns>Entered text, or null when cancelled.</returns>
    Task<string?> PromptTextAsync(string title, string label, string? initialValue = null, string? placeholder = null, bool multiline = false);

    /// <summary>Show a declarative form.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="fields">Field descriptions.</param>
    /// <param name="confirmText">Confirm button text.</param>
    /// <returns>Field values by key, or null when cancelled.</returns>
    Task<IReadOnlyDictionary<string, string>?> ShowFormAsync(string title, IReadOnlyList<FormFieldSpec> fields, string confirmText = "保存");

    /// <summary>Pick one entry from a searchable list.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="options">Entries.</param>
    /// <param name="searchPlaceholder">Search box watermark.</param>
    /// <returns>Chosen entry, or null when cancelled.</returns>
    Task<PickerOption?> PickFromListAsync(string title, IReadOnlyList<PickerOption> options, string? searchPlaceholder = null);

    /// <summary>Show a registered custom modal dialog for a view model.</summary>
    /// <typeparam name="TViewModel">View model type.</typeparam>
    /// <typeparam name="TResult">Result type.</typeparam>
    /// <param name="viewModel">Dialog view model.</param>
    /// <returns>Dialog result.</returns>
    Task<TResult?> ShowCustomAsync<TViewModel, TResult>(TViewModel viewModel)
        where TViewModel : ViewModelBase;

    /// <summary>Show (or re-activate) a non-modal tool window.</summary>
    /// <typeparam name="TViewModel">View model type.</typeparam>
    /// <param name="windowKey">Key identifying the window instance.</param>
    /// <param name="viewModel">Window view model.</param>
    /// <param name="topmost">Whether the window stays on top.</param>
    void ShowToolWindow<TViewModel>(string windowKey, TViewModel viewModel, bool topmost = false)
        where TViewModel : ViewModelBase;

    /// <summary>Close all open non-modal tool windows during application shutdown.</summary>
    void CloseAllToolWindows()
    {
    }
}
