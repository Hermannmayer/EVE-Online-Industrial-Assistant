namespace Eve.Presentation.Services;

/// <summary>Kind of editor used for a form field.</summary>
[System.Diagnostics.CodeAnalysis.SuppressMessage("Naming", "CA1720:Identifier contains type name", Justification = "Contract specified by T04.")]
public enum FormFieldKind
{
    /// <summary>Single-line text.</summary>
    Text,

    /// <summary>Whole number.</summary>
    Integer,

    /// <summary>Decimal number.</summary>
    Decimal,

    /// <summary>Drop-down of fixed options.</summary>
    Combo,

    /// <summary>Boolean check box ("true" / "false").</summary>
    CheckBox,

    /// <summary>Multi-line text.</summary>
    MultilineText,
}

/// <summary>Declarative description of one generic form field.</summary>
/// <param name="Key">Result dictionary key.</param>
/// <param name="Label">Visible label.</param>
/// <param name="Kind">Editor kind.</param>
/// <param name="DefaultValue">Initial value as text.</param>
/// <param name="Options">Options for <see cref="FormFieldKind.Combo"/>.</param>
/// <param name="Placeholder">Watermark text.</param>
/// <param name="IsRequired">Whether an empty value blocks confirmation.</param>
public sealed record FormFieldSpec(
    string Key,
    string Label,
    FormFieldKind Kind,
    string? DefaultValue = null,
    IReadOnlyList<string>? Options = null,
    string? Placeholder = null,
    bool IsRequired = false);

/// <summary>One selectable entry of the generic list picker.</summary>
/// <param name="Id">Stable identifier.</param>
/// <param name="Title">Main text.</param>
/// <param name="Subtitle">Optional secondary text.</param>
public sealed record PickerOption(string Id, string Title, string? Subtitle = null);
