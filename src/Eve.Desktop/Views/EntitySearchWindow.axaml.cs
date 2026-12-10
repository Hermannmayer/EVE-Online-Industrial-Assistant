using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Markup.Xaml;
using Avalonia.Threading;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Views;

/// <summary>A dialog that picks one entity out of a search.</summary>
/// <remarks>
/// <para>
/// Returns the accepted <see cref="EntityRow"/>, or null when cancelled. Double-clicking a hit
/// accepts it, which is the gesture people already use in the main tables.
/// </para>
/// <para>
/// Typing is debounced before it searches. A 40,000-row item table answers a query fast, but
/// not fast enough to run on every keystroke while someone types a Chinese name.
/// </para>
/// </remarks>
public partial class EntitySearchWindow : Window
{
    private readonly EntitySearchViewModel _viewModel;
    private readonly DispatcherTimer _debounce;

    /// <summary>Create the dialog for the XAML loader.</summary>
    public EntitySearchWindow()
        : this(new EntitySearchViewModel("搜索", string.Empty, _ => []))
    {
    }

    /// <summary>Create the dialog bound to a model.</summary>
    /// <param name="viewModel">The model holding the search function.</param>
    public EntitySearchWindow(EntitySearchViewModel viewModel)
    {
        ArgumentNullException.ThrowIfNull(viewModel);
        _viewModel = viewModel;

        AvaloniaXamlLoader.Load(this);
        DataContext = viewModel;
        Title = viewModel.Title;
        this.FindControl<TextBlock>("PromptText")!.Text = viewModel.Prompt;
        this.FindControl<TextBlock>("StatusText")!.Text = viewModel.StatusText;

        var grid = this.FindControl<DataGrid>("ResultGrid")!;
        grid.ItemsSource = viewModel.Results;
        grid.SelectionChanged += (_, _) => viewModel.Selected = grid.SelectedItem as EntityRow;
        grid.DoubleTapped += (_, _) => Accept();

        var box = this.FindControl<TextBox>("KeywordBox")!;
        box.Text = viewModel.Keyword;

        _debounce = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(250) };
        _debounce.Tick += (_, _) =>
        {
            _debounce.Stop();
            RunSearch();
        };

        box.PropertyChanged += (_, args) =>
        {
            if (args.Property != TextBox.TextProperty)
            {
                return;
            }

            _viewModel.Keyword = box.Text ?? string.Empty;
            _debounce.Stop();
            _debounce.Start();
        };

        box.KeyDown += (_, args) =>
        {
            if (args.Key == Key.Enter)
            {
                _debounce.Stop();
                RunSearch();
            }
        };

        this.FindControl<Button>("OkButton")!.Click += (_, _) => Accept();
        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close(null);

        Dispatcher.UIThread.Post(() =>
        {
            box.Focus();
            RunSearch();
        });
    }

    private void RunSearch()
    {
        _viewModel.RunSearch();
        this.FindControl<TextBlock>("StatusText")!.Text = _viewModel.StatusText;
    }

    private void Accept()
    {
        var row = _viewModel.Accept();
        if (row is null)
        {
            this.FindControl<TextBlock>("StatusText")!.Text = "先选中一项。";
            return;
        }

        Close(row);
    }
}
