using Avalonia.Controls;

namespace Eve.Desktop.Dialogs;

/// <summary>Reusable single text value prompt.</summary>
public partial class GenericTextInputWindow : Window
{
    /// <summary>Design-time constructor.</summary>
    public GenericTextInputWindow()
    {
        InitializeComponent();
        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close(null);
        this.FindControl<Button>("OkButton")!.Click += (_, _) => Close(this.FindControl<TextBox>("InputBox")!.Text ?? string.Empty);
    }

    /// <summary>Create the prompt.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="label">Prompt label.</param>
    /// <param name="initialValue">Initial text.</param>
    /// <param name="placeholder">Watermark.</param>
    /// <param name="multiline">Whether several lines are allowed.</param>
    public GenericTextInputWindow(string title, string label, string? initialValue, string? placeholder, bool multiline)
        : this()
    {
        Title = title;
        this.FindControl<TextBlock>("LabelText")!.Text = label;
        var box = this.FindControl<TextBox>("InputBox")!;
        box.Text = initialValue;
        box.PlaceholderText = placeholder;
        if (multiline)
        {
            box.AcceptsReturn = true;
            box.TextWrapping = Avalonia.Media.TextWrapping.Wrap;
            box.MinHeight = 120;
        }
    }
}
