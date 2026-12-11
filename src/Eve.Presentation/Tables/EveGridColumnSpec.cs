namespace Eve.Presentation.Tables;

/// <summary>Horizontal alignment of a grid column's cell content.</summary>
public enum EveColumnAlign
{
    /// <summary>Left aligned.</summary>
    Left,

    /// <summary>Centered.</summary>
    Center,

    /// <summary>Right aligned.</summary>
    Right,
}

/// <summary>How a grid column's width is interpreted.</summary>
public enum EveColumnWidthMode
{
    /// <summary>Fixed pixel width.</summary>
    Pixel,

    /// <summary>Star-proportional width.</summary>
    Star,

    /// <summary>Sized to content.</summary>
    Auto,
}

/// <summary>Rendering kind of a grid column.</summary>
public enum EveColumnKind
{
    /// <summary>Standard text column.</summary>
    Text,

    /// <summary>Async EVE type icon column bound to an integer TypeId.</summary>
    TypeIcon,

    /// <summary>Inline action button column.</summary>
    ActionButton,
}

/// <summary>Declarative column description consumed by the shared data grid control.</summary>
/// <param name="Key">Stable column key.</param>
/// <param name="Header">Header text.</param>
/// <param name="BindingPath">Property path of the displayed value.</param>
/// <param name="SortMemberPath">Property path used for sorting; numeric columns must set it.</param>
/// <param name="Width">Width value; meaning depends on <paramref name="WidthMode"/>.</param>
/// <param name="WidthMode">Width interpretation.</param>
/// <param name="MaxWidth">Optional upper width bound.</param>
/// <param name="Align">Cell content alignment.</param>
/// <param name="ForegroundResourceKey">Optional theme resource key for the cell text colour.</param>
/// <param name="IsNumeric">Whether the column is numeric (sorted by its underlying value).</param>
/// <param name="IsReadOnly">Whether the column is read-only.</param>
/// <param name="CanUserSort">Whether clicking the header sorts.</param>
/// <param name="DefaultVisible">Whether the column is visible by default.</param>
/// <param name="Kind">Column rendering kind.</param>
/// <param name="ActionCommandPath">Command property path for <see cref="EveColumnKind.ActionButton"/>.</param>
/// <param name="ActionVisiblePath">Visibility property path for <see cref="EveColumnKind.ActionButton"/>.</param>
public sealed record EveGridColumnSpec(
    string Key,
    string Header,
    string BindingPath,
    string? SortMemberPath,
    double Width,
    EveColumnWidthMode WidthMode = EveColumnWidthMode.Pixel,
    double? MaxWidth = null,
    EveColumnAlign Align = EveColumnAlign.Left,
    string? ForegroundResourceKey = null,
    bool IsNumeric = false,
    bool IsReadOnly = true,
    bool CanUserSort = true,
    bool DefaultVisible = true,
    EveColumnKind Kind = EveColumnKind.Text,
    string? ActionCommandPath = null,
    string? ActionVisiblePath = null)
{
    /// <summary>Whether this column can be sorted by clicking the header.</summary>
    public bool IsSortable => CanUserSort;
}
