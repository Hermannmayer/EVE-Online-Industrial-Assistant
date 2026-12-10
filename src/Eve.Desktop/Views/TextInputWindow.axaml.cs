using Avalonia.Controls;
using Avalonia.Interactivity;
using Avalonia.Markup.Xaml;
using Avalonia.Threading;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Views;

/// <summary>A dialog that asks for one value.</summary>
/// <remarks>
/// <para>
/// Return value is the accepted text, or null when cancelled. The caller decides what to do
/// with it, which keeps this window free of any business knowledge.
/// </para>
/// <para>
/// The value is not closed on failure: a dialog that closes and silently drops the input makes
/// the user retype everything. The error text stays visible until the next attempt.
/// </para>
/// </remarks>
public partial class TextInputWindow : Window
{
    private readonly TextInputViewModel _viewModel;

    /// <summary>Create the dialog for the XAML loader.</summary>
    public TextInputWindow()
        : this(new TextInputViewModel("输入", string.Empty))
    {
    }

    /// <summary>Create the dialog bound to a model.</summary>
    /// <param name="viewModel">The model holding the value and its rules.</param>
    public TextInputWindow(TextInputViewModel viewModel)
    {
        ArgumentNullException.ThrowIfNull(viewModel);
        _viewModel = viewModel;

        AvaloniaXamlLoader.Load(this);
        DataContext = viewModel;
        Title = viewModel.Title;

        this.FindControl<TextBlock>("PromptText")!.Text = viewModel.Prompt;
        var box = this.FindControl<TextBox>("ValueBox")!;
        box.Text = viewModel.Value;
        box.PropertyChanged += (_, args) =>
        {
            if (args.Property == TextBox.TextProperty)
            {
                viewModel.Value = box.Text ?? string.Empty;
            }
        };

        this.FindControl<Button>("OkButton")!.Click += OnOkClick;
        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close(null);

        // 把焦点放进输入框：用户打开这个窗就是为了打字。
        Dispatcher.UIThread.Post(() =>
        {
            box.Focus();
            box.SelectAll();
        });
    }

    private void OnOkClick(object? sender, RoutedEventArgs e)
    {
        if (!_viewModel.Validate())
        {
            var error = this.FindControl<TextBlock>("ErrorText")!;
            error.Text = _viewModel.ErrorText;
            error.IsVisible = true;
            return;
        }

        Close(_viewModel.Value.Trim());
    }
}
