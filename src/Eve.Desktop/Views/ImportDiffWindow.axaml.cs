using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Views;

/// <summary>A dialog that shows what an import would change.</summary>
/// <remarks>
/// <para>
/// Returns the changes the user accepted, or null when cancelled. Returning the accepted rows
/// rather than a bool means the caller never has to re-derive the decision from the toggles it
/// cannot see.
/// </para>
/// <para>
/// Removals start unticked. They are the one kind that destroys something a re-run cannot
/// restore, and a bulk import should not quietly delete rows because the user clicked through.
/// </para>
/// </remarks>
public partial class ImportDiffWindow : Window
{
    private readonly ImportDiffViewModel _viewModel;

    /// <summary>Create the dialog for the XAML loader.</summary>
    public ImportDiffWindow()
        : this(new ImportDiffViewModel("导入预览", string.Empty, []))
    {
    }

    /// <summary>Create the dialog bound to a model.</summary>
    /// <param name="viewModel">The changes to show.</param>
    public ImportDiffWindow(ImportDiffViewModel viewModel)
    {
        ArgumentNullException.ThrowIfNull(viewModel);
        _viewModel = viewModel;

        AvaloniaXamlLoader.Load(this);
        DataContext = viewModel;
        Title = viewModel.Title;
        this.FindControl<TextBlock>("CaptionText")!.Text = viewModel.Caption;

        var grid = this.FindControl<DataGrid>("DiffGrid")!;
        grid.ItemsSource = viewModel.Rows;

        var added = this.FindControl<CheckBox>("AddedBox")!;
        var modified = this.FindControl<CheckBox>("ModifiedBox")!;
        var removed = this.FindControl<CheckBox>("RemovedBox")!;

        added.Content = $"新增 {viewModel.AddedCount}";
        modified.Content = $"修改 {viewModel.ModifiedCount}";
        removed.Content = $"删除 {viewModel.RemovedCount}";
        added.IsChecked = viewModel.AcceptAdded;
        modified.IsChecked = viewModel.AcceptModified;
        removed.IsChecked = viewModel.AcceptRemoved;

        added.IsCheckedChanged += (_, _) =>
        {
            viewModel.AcceptAdded = added.IsChecked == true;
            RefreshSummary();
        };

        modified.IsCheckedChanged += (_, _) =>
        {
            viewModel.AcceptModified = modified.IsChecked == true;
            RefreshSummary();
        };

        removed.IsCheckedChanged += (_, _) =>
        {
            viewModel.AcceptRemoved = removed.IsChecked == true;
            RefreshSummary();
        };

        // 空导入不给「应用」按钮：点下去什么也不会发生，看起来像卡住了。
        this.FindControl<Button>("ApplyButton")!.IsEnabled = viewModel.Rows.Count > 0;
        this.FindControl<Button>("ApplyButton")!.Click += (_, _) => Close(viewModel.Accepted());
        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close(null);

        RefreshSummary();
    }

    private void RefreshSummary()
    {
        this.FindControl<TextBlock>("SummaryText")!.Text =
            _viewModel.Rows.Count == 0 ? "没有变更。" : _viewModel.SummaryText;
    }
}
