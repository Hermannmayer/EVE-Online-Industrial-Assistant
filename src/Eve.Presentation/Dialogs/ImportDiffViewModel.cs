using CommunityToolkit.Mvvm.ComponentModel;

namespace Eve.Presentation.Dialogs;

/// <summary>What happened to one record between two snapshots.</summary>
public enum DiffKind
{
    /// <summary>Present now, absent before.</summary>
    Added,

    /// <summary>Present both times with a different value.</summary>
    Modified,

    /// <summary>Present before, absent now.</summary>
    Removed,
}

/// <summary>One changed record.</summary>
/// <param name="Kind">Which way it changed.</param>
/// <param name="Key">Identity, used only for display and ordering.</param>
/// <param name="Before">Value before, or empty for an addition.</param>
/// <param name="After">Value now, or empty for a removal.</param>
public sealed record DiffRow(DiffKind Kind, string Key, string Before, string After)
{
    /// <summary>Kind as a label.</summary>
    public string KindText => Kind switch
    {
        DiffKind.Added => "新增",
        DiffKind.Modified => "修改",
        _ => "删除",
    };
}

/// <summary>A dialog that shows what changed before it is applied.</summary>
/// <remarks>
/// <para>
/// Covers v1's <c>ImportReviewDialog</c>, <c>ImportChangeDialog</c> and
/// <c>BlueprintImportChangeDialog</c>. An import that silently rewrites a table is the kind
/// of thing nobody forgives, so the change is shown per record first.
/// </para>
/// <para>
/// The three kinds are toggled independently rather than by one "select all": a bulk import
/// usually has hundreds of additions the user wants as a whole but a handful of removals worth
/// re-reading, so they cannot be decided together.
/// </para>
/// </remarks>
public sealed partial class ImportDiffViewModel : ViewModelBase
{
    /// <summary>Create the model.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="caption">Context line: what was imported, from where.</param>
    /// <param name="rows">The changes.</param>
    public ImportDiffViewModel(string title, string caption, IReadOnlyList<DiffRow> rows)
    {
        ArgumentNullException.ThrowIfNull(rows);
        Title = title;
        Caption = caption;
        Rows = rows;
    }

    /// <summary>Window title.</summary>
    public string Title { get; }

    /// <summary>Context line.</summary>
    public string Caption { get; }

    /// <summary>Every change, unfiltered.</summary>
    public IReadOnlyList<DiffRow> Rows { get; }

    /// <summary>Whether additions are accepted.</summary>
    [ObservableProperty]
    public partial bool AcceptAdded { get; set; } = true;

    /// <summary>Whether modifications are accepted.</summary>
    [ObservableProperty]
    public partial bool AcceptModified { get; set; } = true;

    /// <summary>Whether removals are accepted.</summary>
    /// <remarks>
    /// Off by default while the other two are on. Removals are the one kind that destroys
    /// something the user cannot get back by re-running the import, and v1's own review
    /// dialogs treated them with the same caution.
    /// </remarks>
    [ObservableProperty]
    public partial bool AcceptRemoved { get; set; }

    /// <summary>Additions in the input.</summary>
    public int AddedCount => Rows.Count(row => row.Kind == DiffKind.Added);

    /// <summary>Modifications in the input.</summary>
    public int ModifiedCount => Rows.Count(row => row.Kind == DiffKind.Modified);

    /// <summary>Removals in the input.</summary>
    public int RemovedCount => Rows.Count(row => row.Kind == DiffKind.Removed);

    /// <summary>One-line summary of what applying would do.</summary>
    /// <remarks>
    /// Counts what would actually be applied, not what exists: the user needs to see that
    /// unticking removals really drops them, otherwise the checkbox is decoration.
    /// </remarks>
    public string SummaryText
    {
        get
        {
            var accepted = Accepted();
            if (accepted.Count == 0)
            {
                return "没有勾选任何变更。";
            }

            var added = accepted.Count(row => row.Kind == DiffKind.Added);
            var modified = accepted.Count(row => row.Kind == DiffKind.Modified);
            var removed = accepted.Count(row => row.Kind == DiffKind.Removed);
            return $"将要应用：新增 {added}、修改 {modified}、删除 {removed}";
        }
    }

    /// <summary>The changes the user agreed to.</summary>
    /// <returns>Rows whose kind is ticked.</returns>
    public IReadOnlyList<DiffRow> Accepted()
    {
        return
        [
            .. Rows.Where(row => row.Kind switch
            {
                DiffKind.Added => AcceptAdded,
                DiffKind.Modified => AcceptModified,
                _ => AcceptRemoved,
            }),
        ];
    }

    /// <summary>Refresh the summary when a toggle changes.</summary>
    /// <param name="value">New value.</param>
    /// <remarks>纯通知。</remarks>
    partial void OnAcceptAddedChanged(bool value) => OnPropertyChanged(nameof(SummaryText));

    /// <summary>Refresh the summary when a toggle changes.</summary>
    /// <param name="value">New value.</param>
    /// <remarks>纯通知。</remarks>
    partial void OnAcceptModifiedChanged(bool value) => OnPropertyChanged(nameof(SummaryText));

    /// <summary>Refresh the summary when a toggle changes.</summary>
    /// <param name="value">New value.</param>
    /// <remarks>纯通知。</remarks>
    partial void OnAcceptRemovedChanged(bool value) => OnPropertyChanged(nameof(SummaryText));
}