using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Views;

/// <summary>The parent-decomposition dialog.</summary>
/// <remarks>
/// Returns the number of child plans created. Closing after a partial failure keeps the window
/// open so the status line stays readable -- the reason matters (already decomposed, no recipe,
/// write failed) and each has a different fix.
/// </remarks>
public partial class ParentDecomposeWindow : Window
{
    private readonly ParentDecomposeViewModel _viewModel;

    /// <summary>Create the dialog for the XAML loader.</summary>
    public ParentDecomposeWindow()
        : this(new ParentDecomposeViewModel(0, null, null))
    {
    }

    /// <summary>Create the dialog bound to a model.</summary>
    /// <param name="viewModel">The decomposition model.</param>
    public ParentDecomposeWindow(ParentDecomposeViewModel viewModel)
    {
        ArgumentNullException.ThrowIfNull(viewModel);
        _viewModel = viewModel;

        AvaloniaXamlLoader.Load(this);
        DataContext = viewModel;
        // 空名字时不要留一个光秃秃的「· 」，那看起来像标题被截断了。
        Title = string.IsNullOrWhiteSpace(viewModel.ParentName)
            ? "母项调整（递归拆解）"
            : "母项调整 · " + viewModel.ParentName;
        this.FindControl<TextBlock>("HeaderText")!.Text =
            "勾选要自己造的组件，取消勾选的就是外购。生成后它们成为子计划，材料需求各自计算。";

        this.FindControl<ItemsControl>("RowsHost")!.ItemsSource = viewModel.Children;
        this.FindControl<ItemsControl>("NotesHost")!.ItemsSource = viewModel.Notes;

        this.FindControl<Button>("CloseButton")!.Click += (_, _) => Close(0);
        this.FindControl<Button>("ApplyButton")!.Click += (_, _) =>
        {
            var created = viewModel.Decompose();
            RefreshStatus();
            if (created > 0)
            {
                Close(created);
            }
        };

        RefreshStatus();
    }

    private void RefreshStatus()
    {
        this.FindControl<TextBlock>("SummaryText")!.Text = _viewModel.SummaryText;
        this.FindControl<TextBlock>("StatusText")!.Text = _viewModel.StatusText;
        this.FindControl<Button>("ApplyButton")!.IsEnabled = _viewModel.CanDecompose;
    }
}
