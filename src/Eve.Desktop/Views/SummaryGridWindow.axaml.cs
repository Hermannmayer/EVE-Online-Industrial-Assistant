using Avalonia;
using Avalonia.Controls;
using Avalonia.Input.Platform;
using Avalonia.Layout;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Views;

/// <summary>A read-only table in a dialog.</summary>
/// <remarks>
/// <para>
/// The grid is built in code because the column set varies per caller. Binding a DataGrid to
/// lists of strings would need one row type per table and an indexer binding, which is more
/// machinery than a read-only summary deserves.
/// </para>
/// <para>
/// Copy returns tab-separated text: that is what both spreadsheets and the in-game windows
/// accept, and it survives a cell that contains a comma.
/// </para>
/// </remarks>
public partial class SummaryGridWindow : Window
{
    private readonly SummaryGridViewModel _viewModel;

    /// <summary>Create the dialog for the XAML loader.</summary>
    public SummaryGridWindow()
        : this(new SummaryGridViewModel("汇总", ["列"], []))
    {
    }

    /// <summary>Create the dialog bound to a model.</summary>
    /// <param name="viewModel">The table to show.</param>
    public SummaryGridWindow(SummaryGridViewModel viewModel)
    {
        ArgumentNullException.ThrowIfNull(viewModel);
        _viewModel = viewModel;

        AvaloniaXamlLoader.Load(this);
        DataContext = viewModel;
        Title = viewModel.Title;

        var caption = this.FindControl<TextBlock>("CaptionText")!;
        caption.Text = viewModel.Caption;
        caption.IsVisible = !string.IsNullOrEmpty(viewModel.Caption);

        BuildTable(this.FindControl<Grid>("TableHost")!, viewModel);

        this.FindControl<Button>("CloseButton")!.Click += (_, _) => Close();
        this.FindControl<Button>("CopyButton")!.Click += async (_, _) => await CopyAsync();
    }

    private static void BuildTable(Grid host, SummaryGridViewModel model)
    {
        for (var column = 0; column < model.Columns.Count; column++)
        {
            host.ColumnDefinitions.Add(new ColumnDefinition(GridLength.Auto));
        }

        // 表头
        host.RowDefinitions.Add(new RowDefinition(GridLength.Auto));
        for (var column = 0; column < model.Columns.Count; column++)
        {
            var header = new TextBlock
            {
                Text = model.Columns[column],
                FontWeight = Avalonia.Media.FontWeight.SemiBold,
                Margin = new Thickness(10, 6, 14, 6),
            };
            Grid.SetRow(header, 0);
            Grid.SetColumn(header, column);
            host.Children.Add(header);
        }

        for (var row = 0; row < model.Rows.Count; row++)
        {
            host.RowDefinitions.Add(new RowDefinition(GridLength.Auto));
            for (var column = 0; column < model.Columns.Count; column++)
            {
                var value = column < model.Rows[row].Count ? model.Rows[row][column] : string.Empty;
                var cell = new TextBlock
                {
                    Text = value,
                    Margin = new Thickness(10, 4, 14, 4),
                    HorizontalAlignment = HorizontalAlignment.Right,
                };
                Grid.SetRow(cell, row + 1);
                Grid.SetColumn(cell, column);
                host.Children.Add(cell);
            }
        }
    }

    private async Task CopyAsync()
    {
        var status = this.FindControl<TextBlock>("StatusText")!;
        var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
        if (clipboard is null)
        {
            status.Text = "剪贴板不可用。";
            return;
        }

        try
        {
            await clipboard.SetTextAsync(_viewModel.ToClipboardText());
            status.Text = $"已复制 {_viewModel.Rows.Count} 行。";
        }
        catch (InvalidOperationException)
        {
            status.Text = "复制失败（剪贴板可能被占用）。";
        }
    }
}
