using CommunityToolkit.Mvvm.ComponentModel;

namespace Eve.Presentation.Dialogs;

/// <summary>A dialog that asks for one value.</summary>
/// <remarks>
/// <para>
/// Stands in for v1's <c>InputDialog</c> plus the several near-copies of it (notes, thresholds,
/// run counts). Writing them separately is how the validation rules drift apart -- one copy
/// accepts an empty note and another rejects it.
/// </para>
/// <para>
/// Validation lives here rather than in the window so it can be reasoned about without a UI.
/// The caller decides whether an empty value is allowed, because "clear the note" is a
/// legitimate action while "set the quantity to nothing" is not.
/// </para>
/// </remarks>
public sealed partial class TextInputViewModel : ViewModelBase
{
    /// <summary>Create the dialog model.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="prompt">What is being asked.</param>
    /// <param name="initial">Starting value.</param>
    /// <param name="numeric">Whether the value must parse as a number.</param>
    /// <param name="allowEmpty">Whether an empty value is accepted.</param>
    public TextInputViewModel(
        string title,
        string prompt,
        string initial = "",
        bool numeric = false,
        bool allowEmpty = false)
    {
        Title = title;
        Prompt = prompt;
        Value = initial;
        Numeric = numeric;
        AllowEmpty = allowEmpty;
    }

    /// <summary>Window title.</summary>
    public string Title { get; }

    /// <summary>What the user is being asked.</summary>
    public string Prompt { get; }

    /// <summary>Whether the value must be numeric.</summary>
    public bool Numeric { get; }

    /// <summary>Whether an empty value is accepted.</summary>
    public bool AllowEmpty { get; }

    /// <summary>The value being edited.</summary>
    [ObservableProperty]
    public partial string Value { get; set; } = string.Empty;

    /// <summary>Why the current value cannot be accepted; empty when it can.</summary>
    [ObservableProperty]
    public partial string ErrorText { get; set; } = string.Empty;

    /// <summary>Check the value and explain the problem when it is unusable.</summary>
    /// <returns>True when the value may be submitted.</returns>
    /// <remarks>
    /// Parsing uses the current culture, matching what the user typed: a Chinese Windows
    /// install writes 3.5 as "3.5" and a German one as "3,5", and forcing invariant would
    /// reject half of them with a message that looks like a bug.
    /// </remarks>
    public bool Validate()
    {
        var text = (Value ?? string.Empty).Trim();

        if (text.Length == 0)
        {
            ErrorText = AllowEmpty ? string.Empty : "这一项不能为空。";
            return AllowEmpty;
        }

        if (!Numeric)
        {
            ErrorText = string.Empty;
            return true;
        }

        if (!double.TryParse(
                text,
                System.Globalization.NumberStyles.Float,
                System.Globalization.CultureInfo.CurrentCulture,
                out var parsed))
        {
            ErrorText = $"「{text}」不是数字。";
            return false;
        }

        if (double.IsNaN(parsed) || double.IsInfinity(parsed))
        {
            ErrorText = "这个数值没有意义。";
            return false;
        }

        ErrorText = string.Empty;
        return true;
    }
}