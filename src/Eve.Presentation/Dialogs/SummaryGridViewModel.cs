namespace Eve.Presentation.Dialogs;

/// <summary>A read-only table shown in a dialog.</summary>
/// <remarks>
/// <para>
/// Covers v1's <c>SummaryTableDialog</c>, <c>MaterialsDialog</c> and the missing-materials
/// summary in one window. They differed only in their columns and rows, so three separate
/// windows would be three copies of the same grid with three chances to drift.
/// </para>
/// <para>
/// Columns are plain strings rather than typed properties because the rows come from
/// different queries. Typing them would need one class per table for no gain: nothing here
/// sorts, filters or edits.
/// </para>
/// </remarks>
public sealed class SummaryGridViewModel
{
    /// <summary>Create the model.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="columns">Column headers, left to right.</param>
    /// <param name="rows">Cell text, each row as long as <paramref name="columns"/>.</param>
    /// <param name="caption">Optional line under the title.</param>
    public SummaryGridViewModel(
        string title,
        IReadOnlyList<string> columns,
        IReadOnlyList<IReadOnlyList<string>> rows,
        string caption = "")
    {
        ArgumentNullException.ThrowIfNull(columns);
        ArgumentNullException.ThrowIfNull(rows);
        Title = title;
        Columns = columns;
        Rows = rows;
        Caption = caption;
    }

    /// <summary>Window title.</summary>
    public string Title { get; }

    /// <summary>Column headers.</summary>
    public IReadOnlyList<string> Columns { get; }

    /// <summary>Cell text.</summary>
    public IReadOnlyList<IReadOnlyList<string>> Rows { get; }

    /// <summary>Optional line under the title.</summary>
    public string Caption { get; }

    /// <summary>Render the table as tab-separated text for the clipboard.</summary>
    /// <returns>Header row followed by one line per row.</returns>
    /// <remarks>
    /// Tab-separated because that is what spreadsheets and the in-game windows both accept;
    /// a comma would be the wrong separator for a value that may itself contain one (a name
    /// such as "Damage Control II, Navy Issue").
    /// </remarks>
    public string ToClipboardText()
    {
        var builder = new System.Text.StringBuilder();
        builder.Append(string.Join('\t', Columns)).Append('\n');

        foreach (var row in Rows)
        {
            builder.Append(string.Join('\t', row)).Append('\n');
        }

        return builder.ToString();
    }
}