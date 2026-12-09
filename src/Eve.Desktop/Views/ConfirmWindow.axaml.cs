using Avalonia.Controls;
using Avalonia.Interactivity;

namespace Eve.Desktop.Views;

/// <summary>A minimal yes/no dialog.</summary>
/// <remarks>
/// Destructive actions need a stop before they happen, and the project had none. Kept as a
/// plain window rather than a message box so the wording can explain consequences (which
/// related rows also change) instead of only asking "are you sure".
/// </remarks>
public partial class ConfirmWindow : Window
{
    /// <summary>Create the dialog.</summary>
    public ConfirmWindow()
    {
        InitializeComponent();
        this.FindControl<Button>("OkButton")!.Click += (_, _) => Close(true);
        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close(false);
    }

    /// <summary>Create the dialog with its text filled in.</summary>
    /// <param name="title">Headline.</param>
    /// <param name="body">Consequence text.</param>
    public ConfirmWindow(string title, string body)
        : this()
    {
        this.FindControl<TextBlock>("TitleText")!.Text = title;
        this.FindControl<TextBlock>("BodyText")!.Text = body;
        Title = title;
    }
}
