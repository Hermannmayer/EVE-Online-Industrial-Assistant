using System.Windows.Input;

namespace Eve.Presentation.Tables;

/// <summary>One entry of a grid row context menu.</summary>
/// <param name="Header">Menu text.</param>
/// <param name="Command">Command executed on click.</param>
/// <param name="CommandParameter">Parameter passed to the command.</param>
/// <param name="IsSeparator">Whether the entry is a separator line.</param>
/// <param name="IsDestructive">Whether the entry is drawn as a destructive action.</param>
/// <param name="RequiresSelection">Whether the entry is disabled without a selected row.</param>
/// <param name="SupportsMultiSelect">Whether the entry stays enabled with several rows selected.</param>
public sealed record EveContextMenuItem(
    string Header,
    ICommand? Command = null,
    object? CommandParameter = null,
    bool IsSeparator = false,
    bool IsDestructive = false,
    bool RequiresSelection = true,
    bool SupportsMultiSelect = false,
    IReadOnlyList<EveContextMenuItem>? Children = null);
