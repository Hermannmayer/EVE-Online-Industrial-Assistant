using Avalonia.Controls;
using Avalonia.Controls.Templates;
using Eve.Presentation.Services;

namespace Eve.Desktop.Dialogs;

/// <summary>Reusable searchable single-choice list.</summary>
public partial class GenericListPickerWindow : Window
{
    private readonly IReadOnlyList<PickerOption> _options = [];

    /// <summary>Design-time constructor.</summary>
    public GenericListPickerWindow()
    {
        InitializeComponent();
        var list = this.FindControl<ListBox>("OptionList")!;
        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close(null);
        this.FindControl<Button>("OkButton")!.Click += (_, _) => Close(list.SelectedItem as PickerOption);
        list.DoubleTapped += (_, _) =>
        {
            if (list.SelectedItem is PickerOption chosen)
            {
                Close(chosen);
            }
        };
    }

    /// <summary>Create the picker.</summary>
    /// <param name="title">Window title.</param>
    /// <param name="options">Entries.</param>
    /// <param name="searchPlaceholder">Search watermark.</param>
    public GenericListPickerWindow(string title, IReadOnlyList<PickerOption> options, string? searchPlaceholder)
        : this()
    {
        Title = title;
        _options = options;

        var list = this.FindControl<ListBox>("OptionList")!;
        list.ItemTemplate = new FuncDataTemplate<PickerOption>((option, _) =>
        {
            var panel = new StackPanel { Spacing = 2 };
            var title = new TextBlock { Text = option?.Title, FontSize = 13 };
            title.Bind(TextBlock.ForegroundProperty, title.GetResourceObservable("EveTextPrimary"));
            panel.Children.Add(title);
            if (!string.IsNullOrEmpty(option?.Subtitle))
            {
                var sub = new TextBlock { Text = option.Subtitle, FontSize = 11 };
                sub.Bind(TextBlock.ForegroundProperty, sub.GetResourceObservable("EveTextSecondary"));
                panel.Children.Add(sub);
            }

            return panel;
        });
        list.ItemsSource = options;

        var search = this.FindControl<TextBox>("SearchBox")!;
        search.PlaceholderText = searchPlaceholder;
        search.TextChanged += (_, _) =>
        {
            var needle = (search.Text ?? string.Empty).Trim();
            list.ItemsSource = needle.Length == 0
                ? _options
                : _options.Where(o =>
                    o.Title.Contains(needle, StringComparison.CurrentCultureIgnoreCase)
                    || (o.Subtitle?.Contains(needle, StringComparison.CurrentCultureIgnoreCase) ?? false)).ToList();
        };
    }
}
