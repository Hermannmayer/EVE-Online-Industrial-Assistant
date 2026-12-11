using System.Globalization;
using Avalonia.Controls;
using Eve.Presentation.Services;

namespace Eve.Desktop.Dialogs;

/// <summary>Reusable declarative form window.</summary>
public partial class GenericFormWindow : Window
{
    private readonly List<(FormFieldSpec Spec, Control Editor)> _editors = [];

    /// <summary>Design-time constructor.</summary>
    public GenericFormWindow()
    {
        InitializeComponent();
        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close(null);
        this.FindControl<Button>("OkButton")!.Click += (_, _) => TryConfirm();
    }

    /// <summary>Create the form.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="fields">Field descriptions.</param>
    /// <param name="confirmText">Confirm button text.</param>
    public GenericFormWindow(string title, IReadOnlyList<FormFieldSpec> fields, string confirmText)
        : this()
    {
        Title = title;
        this.FindControl<Button>("OkButton")!.Content = confirmText;
        var host = this.FindControl<StackPanel>("FieldHost")!;

        foreach (var spec in fields)
        {
            Control editor = spec.Kind switch
            {
                FormFieldKind.CheckBox => new CheckBox
                {
                    IsChecked = string.Equals(spec.DefaultValue, "true", StringComparison.OrdinalIgnoreCase),
                },
                FormFieldKind.Combo => BuildCombo(spec),
                _ => BuildTextBox(spec),
            };

            _editors.Add((spec, editor));
            var label = new TextBlock
            {
                Text = spec.IsRequired ? spec.Label + " *" : spec.Label,
                FontSize = 12,
            };
            label.Bind(TextBlock.ForegroundProperty, label.GetResourceObservable("EveTextSecondary"));
            host.Children.Add(label);
            host.Children.Add(editor);
        }
    }

    private static ComboBox BuildCombo(FormFieldSpec spec)
    {
        var combo = new ComboBox { ItemsSource = spec.Options ?? [], HorizontalAlignment = Avalonia.Layout.HorizontalAlignment.Stretch };
        combo.SelectedItem = spec.DefaultValue;
        return combo;
    }

    private static TextBox BuildTextBox(FormFieldSpec spec)
    {
        var box = new TextBox { Text = spec.DefaultValue, PlaceholderText = spec.Placeholder };
        if (spec.Kind == FormFieldKind.MultilineText)
        {
            box.AcceptsReturn = true;
            box.TextWrapping = Avalonia.Media.TextWrapping.Wrap;
            box.MinHeight = 90;
        }

        return box;
    }

    private static string ReadValue(FormFieldSpec spec, Control editor) => editor switch
    {
        CheckBox check => check.IsChecked == true ? "true" : "false",
        ComboBox combo => combo.SelectedItem?.ToString() ?? string.Empty,
        TextBox box => (box.Text ?? string.Empty).Trim(),
        _ => string.Empty,
    };

    private void TryConfirm()
    {
        var result = new Dictionary<string, string>(StringComparer.Ordinal);
        var error = this.FindControl<TextBlock>("ErrorText")!;

        foreach (var (spec, editor) in _editors)
        {
            var value = ReadValue(spec, editor);
            if (spec.IsRequired && value.Length == 0)
            {
                Fail(error, $"「{spec.Label}」不能为空");
                return;
            }

            if (value.Length > 0
                && ((spec.Kind == FormFieldKind.Integer && !long.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out _))
                    || (spec.Kind == FormFieldKind.Decimal && !decimal.TryParse(value, NumberStyles.Number, CultureInfo.InvariantCulture, out _))))
            {
                Fail(error, $"「{spec.Label}」必须是数字");
                return;
            }

            result[spec.Key] = value;
        }

        Close(result);
    }

    private static void Fail(TextBlock error, string message)
    {
        error.Text = message;
        error.IsVisible = true;
    }
}
